"""shelf-sync CLI — local folder connector for OpenShelf."""

from __future__ import annotations

import platform
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from . import __version__

app = typer.Typer(
    name="shelf-sync",
    help="Sync local folders to OpenShelf RAG document search system.",
    invoke_without_command=True,
)
console = Console()


@app.callback()
def main_callback(ctx: typer.Context):
    """Callback to handle double-click mode (no arguments)."""
    if ctx.invoked_subcommand is None:
        interactive_wizard()


def interactive_wizard():
    from .config import SyncConfig
    from .sync import run_sync

    console.print("[bold blue]OpenShelf Sync Interactive Mode[/bold blue]")
    
    cfg = SyncConfig.load()
    updated = False
    if not cfg.server_url:
        cfg.server_url = typer.prompt("OpenShelf server URL", type=str)
        updated = True
    if not cfg.api_token:
        cfg.api_token = typer.prompt("API token for authentication", type=str)
        updated = True
    
    if updated:
        path = cfg.write_initial()
        console.print(f"[green]Config written to {path}[/green]")
    
    if updated and platform.system() == "Windows":
        if typer.confirm("Do you want to add 'Sync to OpenShelf' to Windows right-click menu?"):
            install_context_menu_windows()
            console.print("[green]Context menu installed![/green]")
            
    # Ask about AI processing
    cfg.ai_processing_enabled = typer.confirm("Enable AI processing (embedding) for synced files?", default=True)

    target_path = Path.cwd()
    console.print(f"\n[bold]Starting sync for:[/bold] {target_path}")
    
    try:
        run_sync(target_path, cfg)
    except Exception as e:
        console.print(f"[red]Error during sync:[/red] {e}")

    # Pause before exit so user can read the output
    console.input("\n[dim]Press Enter to exit...[/dim]")


@app.command()
def init(
    server_url: str = typer.Option("", help="OpenShelf server URL"),
    api_token: str = typer.Option("", help="API token for authentication"),
):
    """Initialize shelf-sync configuration."""
    from .config import SyncConfig

    cfg = SyncConfig(server_url=server_url, api_token=api_token)
    path = cfg.write_initial()
    console.print(f"[green]Config written to {path}[/green]")
    console.print("Edit the file to set server_url and api_token.")


@app.command()
def scan(
    path: Path = typer.Argument(..., help="Local folder to scan"),
    show_hash: bool = typer.Option(False, "--hash", help="Compute content hashes"),
):
    """Scan a local folder and display results (dry-run)."""
    from .manifest import build_manifest

    if not path.is_dir():
        console.print(f"[red]Not a directory: {path}[/red]")
        raise typer.Exit(1)

    manifest = build_manifest(path, compute_hash=show_hash)

    table = Table(title=f"Scan: {path}")
    table.add_column("Type", width=5)
    table.add_column("Path")
    table.add_column("Size", justify="right")
    table.add_column("Hash", width=16)

    for entry in sorted(manifest.entries, key=lambda e: e.rel_path):
        etype = "DIR" if entry.is_dir else "FILE"
        size = "-" if entry.is_dir else _fmt_size(entry.size)
        h = entry.content_hash[:16] if entry.content_hash else "-"
        table.add_row(etype, entry.rel_path, size, h)

    console.print(table)
    files = sum(1 for e in manifest.entries if not e.is_dir)
    dirs = sum(1 for e in manifest.entries if e.is_dir)
    console.print(f"\n[bold]{files}[/bold] files, [bold]{dirs}[/bold] directories")


@app.command()
def sync(
    path: Path = typer.Argument(..., help="Local folder to sync"),
    config_file: Optional[Path] = typer.Option(None, "--config", "-c", help="Config file path"),
    disable_ai: bool = typer.Option(False, "--disable-ai", help="Disable AI processing (embedding) for uploaded files"),
):
    """Sync a local folder to the OpenShelf server."""
    from .config import SyncConfig
    from .sync import run_sync

    if not path.is_dir():
        console.print(f"[red]Not a directory: {path}[/red]")
        raise typer.Exit(1)

    cfg = SyncConfig.load(config_file)
    if not cfg.server_url or not cfg.api_token:
        console.print("[red]server_url and api_token must be set. Run 'shelf-sync init' first.[/red]")
        raise typer.Exit(1)
        
    cfg.ai_processing_enabled = not disable_ai

    run_sync(path, cfg)


@app.command()
def status(
    config_file: Optional[Path] = typer.Option(None, "--config", "-c"),
):
    """Show the last sync status."""
    from .config import SyncConfig
    from .local_db import LocalDB

    cfg = SyncConfig.load(config_file)
    db = LocalDB(cfg.db_path)
    try:
        last = db.get_last_sync()
        if not last:
            console.print("[dim]No sync history found.[/dim]")
            return

        table = Table(title="Last Sync")
        table.add_column("Field")
        table.add_column("Value")
        for k, v in last.items():
            table.add_row(str(k), str(v))
        console.print(table)
    finally:
        db.close()


@app.command()
def version():
    """Show version."""
    console.print(f"shelf-sync {__version__}")


def _fmt_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    elif size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    elif size < 1024 * 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    return f"{size / 1024 / 1024 / 1024:.2f} GB"


@app.command(name="install-menu")
def install_menu():
    """Install Windows right-click context menu."""
    if platform.system() != "Windows":
        console.print("[red]This feature is only available on Windows.[/red]")
        raise typer.Exit(1)
    
    install_context_menu_windows()
    console.print("[green]Context menu installed successfully![/green]")
    console.print("You can now right-click any folder and select 'Sync to OpenShelf'.")


def install_context_menu_windows():
    import winreg
    import os
    
    exe_path = sys.executable
    script_path = os.path.abspath(sys.argv[0])
    project_root = os.path.dirname(os.path.dirname(script_path))
    
    # Detect if we are running as a pip-installed script or PyInstaller exe
    if not exe_path.lower().endswith("shelf-sync.exe") and "shelf-sync" in script_path.lower():
        # Run via cmd.exe to ensure correct working directory, module import, and pause at the end
        command = f'cmd.exe /c "cd /d "{project_root}" && "{exe_path}" -m shelf_sync.cli sync "%V" & pause"'
    else:
        # For .exe, we can just run it directly and pause
        command = f'cmd.exe /c ""{exe_path}" sync "%V" & pause"'
    
    # 1. Right-click inside a folder (Background)
    key_bg = r"Software\Classes\Directory\Background\shell\OpenShelfSync"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_bg) as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "Sync to OpenShelf")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_bg + r"\command") as key:
        winreg.SetValue(key, "", winreg.REG_SZ, command)
        
    # 2. Right-click ON a folder
    key_dir = r"Software\Classes\Directory\shell\OpenShelfSync"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_dir) as key:
        winreg.SetValue(key, "", winreg.REG_SZ, "Sync to OpenShelf")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_dir + r"\command") as key:
        # For directory, %1 is the target folder path
        command_dir = command.replace('"%V"', '"%1"')
        winreg.SetValue(key, "", winreg.REG_SZ, command_dir)


if __name__ == "__main__":
    app()
