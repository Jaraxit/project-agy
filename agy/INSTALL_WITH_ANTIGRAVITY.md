# Legacy Notice: Antigravity-Guided Install

Project AGY (`v2.4.6.1+`) now ships with **real standalone Windows installers** and a **built-in self-updater** — you no longer need to ask Antigravity to install or update it for you.

- **One-line PowerShell installer:**
  ```powershell
  irm https://raw.githubusercontent.com/Jaraxit/project-agy/main/install.ps1 | iex
  ```
- **Native GUI Setup Wizard:** double-click `Install Project AGY.bat` (or run `.\install.ps1 -Gui`).
- **Auto-Updater:** click **Update & Restart** in AgyHub, double-click `Update Project AGY.bat`, or run `python project_agy.py --update`.
- **Full guide:** see [`docs/INSTALL.md`](../docs/INSTALL.md).
