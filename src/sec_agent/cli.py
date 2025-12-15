"""Command-line interface for SEC Filing Research Agent."""

import asyncio
import logging
import sys
from datetime import date, datetime
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.logging import RichHandler

from .agent import SECFilingAgent, create_agent
from .config import load_config, get_config
from .models import Priority


# Set up rich console
console = Console()

# Create CLI app
app = typer.Typer(
    name="sec-agent",
    help="SEC Filing Research Agent - Monitor SEC EDGAR filings for investment signals",
    add_completion=False,
)


def setup_logging(verbose: bool = False):
    """Set up logging with rich handler."""
    level = logging.DEBUG if verbose else logging.INFO

    logging.basicConfig(
        level=level,
        format="%(message)s",
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )


@app.command()
def report(
    date_str: str = typer.Option(
        None,
        "--date", "-d",
        help="Report date (YYYY-MM-DD). Default: today"
    ),
    output: str = typer.Option(
        None,
        "--output", "-o",
        help="Output file path. Default: reports/daily/"
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose", "-v",
        help="Enable verbose logging"
    ),
):
    """Generate a daily SEC filing intelligence report."""
    setup_logging(verbose)

    # Parse date
    if date_str:
        try:
            report_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            console.print("[red]Invalid date format. Use YYYY-MM-DD[/red]")
            raise typer.Exit(1)
    else:
        report_date = date.today()

    console.print(Panel(
        f"[bold blue]Generating SEC Filing Report[/bold blue]\n"
        f"Date: {report_date}",
        title="SEC Filing Agent"
    ))

    async def run():
        agent = await create_agent()
        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                console=console,
            ) as progress:
                progress.add_task("Processing filings...", total=None)
                report_content = await agent.generate_daily_report(report_date)

            # Display summary
            console.print("\n[green]Report generated successfully![/green]")

            # Show where it was saved
            report_path = agent.report_generator.get_latest_report()
            if report_path:
                console.print(f"Saved to: [cyan]{report_path}[/cyan]")

            # If output specified, also save there
            if output:
                with open(output, "w") as f:
                    f.write(report_content)
                console.print(f"Also saved to: [cyan]{output}[/cyan]")

        finally:
            await agent.close()

    asyncio.run(run())


@app.command()
def monitor(
    forms: str = typer.Option(
        None,
        "--forms", "-f",
        help="Comma-separated form types to monitor (e.g., '4,8-K,S-1')"
    ),
    interval: int = typer.Option(
        300,
        "--interval", "-i",
        help="Polling interval in seconds"
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose", "-v",
        help="Enable verbose logging"
    ),
):
    """Start real-time monitoring of SEC filings."""
    setup_logging(verbose)

    form_types = None
    if forms:
        form_types = [f.strip() for f in forms.split(",")]

    console.print(Panel(
        f"[bold blue]Real-Time SEC Filing Monitor[/bold blue]\n"
        f"Forms: {form_types or 'All tracked forms'}\n"
        f"Interval: {interval}s\n\n"
        f"[yellow]Press Ctrl+C to stop[/yellow]",
        title="SEC Filing Agent"
    ))

    async def run():
        agent = await create_agent()
        try:
            await agent.start_monitoring(form_types)
        except KeyboardInterrupt:
            console.print("\n[yellow]Stopping monitor...[/yellow]")
            agent.stop_monitoring()
        finally:
            await agent.close()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


@app.command()
def fetch(
    form_type: str = typer.Argument(
        ...,
        help="Form type to fetch (e.g., '4', '8-K', '13F-HR', 'S-1')"
    ),
    count: int = typer.Option(
        20,
        "--count", "-n",
        help="Number of filings to fetch"
    ),
    process: bool = typer.Option(
        False,
        "--process", "-p",
        help="Process and score the filings"
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose", "-v",
        help="Enable verbose logging"
    ),
):
    """Fetch recent filings of a specific type."""
    setup_logging(verbose)

    console.print(f"[bold]Fetching {count} recent {form_type} filings...[/bold]\n")

    async def run():
        agent = await create_agent()
        try:
            from .ingestion.rss_monitor import RSSMonitor
            monitor = RSSMonitor()
            filings = await monitor.fetch_latest_filings(form_type, count)

            # Display table
            table = Table(title=f"Recent {form_type} Filings")
            table.add_column("Date", style="cyan")
            table.add_column("Company", style="green")
            table.add_column("CIK")
            table.add_column("Accession")

            for filing in filings[:count]:
                table.add_row(
                    str(filing.filing_date),
                    filing.company_name[:40],
                    filing.cik,
                    filing.accession_number,
                )

            console.print(table)

            # Process if requested
            if process:
                console.print("\n[bold]Processing filings...[/bold]\n")

                results = await agent.process_filings_batch(filings[:count], send_alerts=False)

                # Show scores
                score_table = Table(title="Filing Scores")
                score_table.add_column("Company")
                score_table.add_column("Score", justify="right")
                score_table.add_column("Priority")
                score_table.add_column("Signals")

                for filing, _, score_result in sorted(results, key=lambda x: x[2].score, reverse=True):
                    priority_style = {
                        Priority.CRITICAL: "red bold",
                        Priority.HIGH: "yellow",
                        Priority.MEDIUM: "blue",
                        Priority.LOW: "green",
                        Priority.MONITOR: "dim",
                    }.get(score_result.priority, "")

                    score_table.add_row(
                        filing.company_name[:30],
                        str(score_result.score),
                        f"[{priority_style}]{score_result.priority.value}[/{priority_style}]",
                        "; ".join(score_result.signals[:2]),
                    )

                console.print(score_table)

        finally:
            await agent.close()

    asyncio.run(run())


@app.command()
def lookup(
    identifier: str = typer.Argument(
        ...,
        help="Ticker symbol or CIK to look up"
    ),
    filings: bool = typer.Option(
        False,
        "--filings", "-f",
        help="Also show recent filings"
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose", "-v",
        help="Enable verbose logging"
    ),
):
    """Look up company information by ticker or CIK."""
    setup_logging(verbose)

    async def run():
        agent = await create_agent()
        try:
            company = await agent.lookup_company(identifier)

            if not company:
                console.print(f"[red]Company not found: {identifier}[/red]")
                raise typer.Exit(1)

            # Display company info
            console.print(Panel(
                f"[bold]{company['name']}[/bold]\n\n"
                f"Ticker: [cyan]{company['ticker'] or 'N/A'}[/cyan]\n"
                f"CIK: {company['cik']}\n"
                f"Sector: {company['sector'] or 'N/A'}\n"
                f"Exchange: {company['exchange'] or 'N/A'}",
                title="Company Information"
            ))

            # Show filings if requested
            if filings:
                console.print("\n[bold]Recent Filings:[/bold]\n")

                filing_list = await agent.get_company_filings(company['cik'], limit=10)

                table = Table()
                table.add_column("Date", style="cyan")
                table.add_column("Form")
                table.add_column("Accession")

                for f in filing_list:
                    table.add_row(
                        str(f.filing_date),
                        f.form_type,
                        f.accession_number,
                    )

                console.print(table)

        finally:
            await agent.close()

    asyncio.run(run())


@app.command()
def init(
    verbose: bool = typer.Option(
        False,
        "--verbose", "-v",
        help="Enable verbose logging"
    ),
):
    """Initialize the database and configuration."""
    setup_logging(verbose)

    console.print("[bold]Initializing SEC Filing Agent...[/bold]\n")

    async def run():
        from .context.database import init_database

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            progress.add_task("Creating database...", total=None)
            await init_database()

        console.print("[green]Database initialized successfully![/green]")

        # Check config
        config = get_config()
        console.print(f"\nConfiguration loaded:")
        console.print(f"  Database: [cyan]{config.database_url}[/cyan]")
        console.print(f"  Reports: [cyan]{config.reports_directory}[/cyan]")
        console.print(f"  Tracked institutions: [cyan]{len(config.tracked_institutions)}[/cyan]")
        console.print(f"  Tracked activists: [cyan]{len(config.tracked_activists)}[/cyan]")

    asyncio.run(run())


@app.command()
def alerts(
    days: int = typer.Option(
        1,
        "--days", "-d",
        help="Show alerts from the last N days"
    ),
    priority: str = typer.Option(
        None,
        "--priority", "-p",
        help="Filter by priority (critical, high, medium, low)"
    ),
):
    """View recent alerts."""
    from pathlib import Path

    config = get_config()
    alerts_dir = Path(config.alerts_directory)

    if not alerts_dir.exists():
        console.print("[yellow]No alerts directory found[/yellow]")
        return

    # Get alert files
    alert_files = sorted(alerts_dir.glob("alert_*.md"), reverse=True)

    if not alert_files:
        console.print("[yellow]No alerts found[/yellow]")
        return

    # Filter by date
    from datetime import timedelta
    cutoff = datetime.now() - timedelta(days=days)

    table = Table(title=f"Alerts (Last {days} days)")
    table.add_column("Time", style="cyan")
    table.add_column("Priority")
    table.add_column("Category")
    table.add_column("File")

    for alert_file in alert_files[:50]:
        # Parse filename: alert_YYYYMMDD_HHMMSS_category.md
        parts = alert_file.stem.split("_")
        if len(parts) >= 4:
            date_str = parts[1]
            time_str = parts[2]
            category = "_".join(parts[3:])

            try:
                alert_time = datetime.strptime(f"{date_str}_{time_str}", "%Y%m%d_%H%M%S")
                if alert_time < cutoff:
                    continue

                # Read file to get priority
                content = alert_file.read_text()
                alert_priority = "unknown"
                for p in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
                    if p in content:
                        alert_priority = p.lower()
                        break

                # Filter by priority if specified
                if priority and alert_priority != priority.lower():
                    continue

                priority_style = {
                    "critical": "red bold",
                    "high": "yellow",
                    "medium": "blue",
                    "low": "green",
                }.get(alert_priority, "")

                table.add_row(
                    alert_time.strftime("%Y-%m-%d %H:%M"),
                    f"[{priority_style}]{alert_priority}[/{priority_style}]",
                    category,
                    alert_file.name,
                )
            except ValueError:
                continue

    console.print(table)


@app.callback()
def main():
    """SEC Filing Research Agent - Monitor SEC EDGAR filings for investment signals."""
    pass


def run_cli():
    """Entry point for the CLI."""
    app()


if __name__ == "__main__":
    run_cli()
