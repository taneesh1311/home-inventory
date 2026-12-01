# Home Inventory 1.2.0 Mac handoff

Build from the background hub PR branch, `codex/background-desktop-hub`. Use a local checkout outside OneDrive. The same launcher and PyInstaller spec build Windows and Mac. Mac uses an AppKit menu bar item on pywebview's Cocoa loop and a per-user LaunchAgent for hidden startup.

```bash
git fetch origin codex/background-desktop-hub
git switch --track origin/codex/background-desktop-hub
bash desktop/build-mac.sh
.venv-desktop/bin/python desktop/smoke.py "dist/Home Inventory.app/Contents/MacOS/Home Inventory"
```

Use Python 3.13. The build produces `dist/Home Inventory.app` and `dist/HomeInventory-1.2.0-<arch>.dmg`. The Mac workflow also builds Apple Silicon and Intel DMGs. Use the CI artifact for Away from home if the local checkout has no private Cloud service address. Keep any local configuration in the ignored `inventory_hub/cloud_url.txt`, outside Git. See [desktop app packaging](desktop-app.md) for optional signing and notarization.

On the Mac, drag the app to Applications before opening it. Use a disposable inventory for setup if the Mac is not already the owner's hub.

1. Open Home Inventory and confirm the menu bar icon appears. Close the red window button, then open an inventory page from the phone. Verify LAN and Away from home separately if they are enabled. Away from home should be tested using cellular data.
2. Use **Open Home Inventory**, **Phones and devices** and **Away from home** from the menu bar. Check that opening the app again in Finder brings forward the existing window. Check the window also comes forward when minimized.
3. Enable **Start when the computer starts**, log out and back in, and confirm the hub returns without opening a window. Repeat with the setting off. The LaunchAgent runs after macOS login to this user account.
4. Toggle **Keep this computer awake** and check `pmset -g assertions` for the `caffeinate` idle sleep assertion. Check that it disappears when disabled. The display can sleep.
5. Quit from the menu bar and try Command+Q separately. Confirm the hub stops responding and its `cloudflared` and `caffeinate` children, if running, have stopped.

CI starts the packaged app in native hidden mode, checks its LaunchAgent and exercises duplicate launches and shutdown. The local smoke command above uses browser mode. The native menu, Finder reopen, macOS login and sleep behaviour need a Mac desktop session.
