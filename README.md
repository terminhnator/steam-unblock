# Steam Unblock

A [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin for the Steam Deck. It adds entries to `/etc/hosts` so the Steam store and community load on ISPs that block them (for example, some ISPs in Vietnam).

The default entries are:

```
23.48.10.112   store.steampowered.com
104.69.160.135 steamcommunity.com
```

## What it does

- Writes its entries at the top of `/etc/hosts`, between `# BEGIN steam-unblock` and `# END steam-unblock`. Linux uses the first line that matches a hostname, so these entries win over any older lines for the same hosts. It doesn't touch anything else in the file, but it warns you about older lines for the same hosts.
- Re-applies the entries every time the Deck boots, so they come back if a SteamOS update resets `/etc/hosts`.
- Lets you turn the override on or off from the Quick Access menu. Off removes the block.
- Lets you add, edit or delete entries on the Deck. It checks the IP and hostname format before saving.
- Has a **Test connections** button. It connects over HTTPS to each IP using its hostname and shows ✓ or ✗ for each one. Use it to find out when an IP stops working.
- Has a **Restart Steam** button, because Steam can keep using old addresses until it restarts.
- Backs up your original `/etc/hosts` once, to `~/homebrew/settings/steam-unblock/hosts.original`.
- Removes its block from `/etc/hosts` when you uninstall the plugin.

## Install

### 1. Install Decky Loader (skip this if you already have it)

1. Press the **STEAM** button, then go to **Power → Switch to Desktop**.
2. Open a browser, go to <https://decky.xyz>, and download the installer.
3. Run the installer and choose **Release**.
4. Go back to Game Mode. The Decky plug icon now shows in the Quick Access menu (the **…** button).

### 2. Enable Developer mode in Decky

1. Open Quick Access (**…**), then the Decky tab (plug icon), then the gear icon.
2. Turn on **Developer mode**.

### 3. Install the plugin from its URL

1. In Decky settings, open the **Developer** section.
2. In **Install Plugin from URL**, enter:

   ```
   https://github.com/terminhnator/steam-unblock/releases/latest/download/steam-unblock.zip
   ```

3. Select **Install** and confirm.
4. Open **Steam Unblock** in the Decky tab. The status should say **Applied ✓**.
5. Select **Restart Steam**.

To update the plugin, install from the same URL again.

## If Steam is still blocked

1. Select **Test connections**. If an entry shows ✗, its IP no longer works.
2. Find a working IP, for example the one that works in your PC's hosts file. Then select the entry and change its IP.
3. If another Steam domain is blocked (such as `help.steampowered.com`), select **+ Add entry** and add it.
4. Select **Restart Steam**.

## Development

```
pnpm install
pnpm build
```

Pushing a tag such as `v1.0.1` makes GitHub Actions build `steam-unblock.zip` and attach it to a GitHub release.
