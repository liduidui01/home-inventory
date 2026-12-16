# Home Inventory

**English** | [简体中文](README.zh-CN.md)

<img src="web/src/assets/home-inventory-web-icon.svg" width="72" height="72" alt="Home Inventory app icon" />

Home Inventory helps you find things around the house, see how much you have left, and decide what to use or restock next. Track items and expiration dates, set reminders, and make reusable checklists. The core features work locally without a cloud account.

The web app uses **Vue 3, TypeScript, PHP, and SQLite**. The standalone Windows app runs the interface and a local server using **C#, WinForms, and CefSharp**. The offline Android app uses **Capacitor and Kotlin** to access native features and a local database. Both installed apps can connect to an AI provider of your choice.

**Android v1.21.0 · Web and Windows v1.20.0** · In active development · [MIT License](LICENSE)

Documentation in Chinese · [User guide](docs/USER-GUIDE.md) · [Build and test guide](docs/BUILDING.md) · [Release history](docs/DEVELOPMENT-HISTORY.md) · [Release files](docs/DISTRIBUTIONS.md)

## Highlights

- **Find what you own.** Record locations, categories, quantities, photos, and dates. Update stock as you use an item.
- **Keep your data locally.** Back up your household data or transfer it between devices on the same local network.
- **Manage inventory by chat.** Ask the AI assistant to add items, check stock, or update tasks and checklists. It uses the app's own tools to make changes and verify the results.
- **Use a layout built for your device.** Windows and Android share Vue components but have their own navigation and layouts. Windows uses the PHP backend and Android runs the same operations in Kotlin.

## Features

| Area | What you can do |
|---|---|
| Items and stock | Add and edit items, attach photos, search and filter, log usage, restock, set minimum quantities, move or categorize items in bulk, undo changes, archive and restore items, and review history. |
| Search and drafts | Search local items by multiple keywords on the web home page. Preview filters and save views on the Items page. In the installed apps, ask the assistant about stock, tasks, and checklists. Recover local drafts for items, tasks, checklists, and photos. |
| Organization | Manage locations, categories, brands, tags, statuses, and units. Choose which fields to show and add custom fields for each category. |
| Dates and costs | Track purchase and expiration dates, shelf life, total purchase price, and daily cost. Choose how far in advance to send a reminder and at what time. |
| Reminders and calendar | Review expiring items and low stock. Add tasks with optional dates, reminders, and recurrence. Swipe between weeks or months on Android, use arrow keys on desktop, reorder tasks, and undo changes. |
| Checklists and outfits | Create reusable lists for outings or trips, link inventory items, check them off, and reset the list. Group clothing by type to plan outfits. |
| Member names | Change your nickname in Settings. Past entries by the same member show the updated name. |
| Files and backups | Import Excel orders, import and export CSV or JSON, and back up or restore the entire household, including photos. |
| Device transfers | Pair two Android phones or a Windows PC and an Android phone by QR code. Transfer the full database in either direction and undo the most recent transfer on the receiving device. |
| Android notifications | Get expiration alerts offline, choose the reminder time, and manage notification permissions. |
| AI assistant | Add, categorize, find, edit, and archive items. Manage tasks and checklists, ask for organizing tips, verify actions, and undo supported changes. |
| Suggestions | Analyze recent activity at startup, see suggested questions, edit your preference profile, test connections, and retry failed requests. |

**A manual transfer replaces the entire database on the receiving device.** Changes from the two devices are never merged automatically. Archived items can be restored. Permanent deletion requires confirmation.

### Getting around

- **Web** opens in Search. Try entering a location and an item name together to narrow the results.
- **Windows** opens in the AI assistant. The sidebar takes you to Overview, Items, Tasks, and Checklists.
- **Android** opens in Tasks. Browse your schedule and inventory history by day, week, or month. Use the bottom tabs to switch between Tasks, Assistant, and Items. The **+** button adds a task, starts a conversation, or adds an item depending on the current tab. A task only needs a name. Long-press and drag to reorder tasks, or use the More menu.

Both installed apps support offline Chinese dictation and suggested questions. On Android, the assistant opens to a conversation list. Open a chat for a full-screen view. Suggestions appear only in new chats and draw on recent activity and your preferences. You can read Markdown replies, copy them, and check model usage.

Attach images or files to a conversation. The app checks and imports supported order files and spreadsheets locally.

## Using the AI assistant

Try asking in plain language.

```text
I bought 2 packs of tissues and 3 hand warmers. They're all in the living room cabinet.
What food do we have at home? What should I restock?
Remind me to replace the filter next New Year's Day. Also make a going-out checklist with keys and an umbrella.
What did you just add? Did the last restock go through?
```

- **Categories and dates.** The assistant uses the item name and context to pick an existing category. It creates one if none fits. If you omit the purchase date, it uses today's date.
- **Changes and verification.** The assistant uses local app functions to look up, preview, save, and verify changes. It can add everyday items directly. Follow the prompts to confirm edits and organizing tasks. You can undo supported actions.
- **Providers and models.** Choose a connection and model from the catalog. Update keys for existing Cherry and HX connections in Settings. Other options include DeepSeek, ChatGPT via the OpenAI API, and custom proxy endpoints.
- **Preferences.** Edit your profile in Settings to guide future conversations, organizing suggestions, and search answers. Automatic summaries preserve your edits.
- **Automatic analysis.** When enabled, the app reviews recent activity at startup. If records or conversation topics change, it waits at least 15 minutes of active use between updates. Windows also reviews the full inventory after each hour of active use. On Android, you can request a full review in chat.

The built-in assistant is available in the Windows and Android apps. Configure the service endpoint, model, and API key for your provider. **Your provider may charge for model usage.** Analysis uses inventory, recent activity, chats, and preferences. It excludes photos and member profiles. You can disable automatic analysis and continue using all core inventory features.

## Architecture

| Component | Technology | Responsibilities |
|---|---|---|
| Shared frontend | Vue 3, TypeScript, Vue Router, Vite | Pages, forms, status displays, and AI interactions |
| Web and Windows backend | PHP, PDO SQLite | Household data, transactions, imports and exports, APIs, and action receipts |
| Windows desktop | C#, .NET Framework 4.8, WinForms, CefSharp/CEF | Desktop window, local PHP process, file dialogs, device transfers, and native AI integration |
| Android | Capacitor 8, Kotlin, Android WebView, SQLite | Offline operations, database access, notifications, QR scanning, device transfers, and native AI integration |
| AI requests and storage | Native HTTP and DPAPI on Windows, OkHttp and Android Keystore with AES-GCM on Android | Model requests and encrypted local storage for AI settings, chats, and preferences |
| Builds and tests | Python, PHP test scripts, browser checks, Android unit tests | Packaging, isolated testing, and release verification |

```mermaid
flowchart TD
    UI["Shared Vue / TypeScript interface"]
    UI --> WEB["Web / Windows PHP API"]
    UI --> ANDROID["Android native services via Capacitor + Kotlin"]
    WEB --> DB1["Local SQLite database"]
    ANDROID --> DB2["Android SQLite database"]
    UI --> AI["Windows / Android native AI bridge"]
    AI --> MODEL["Configured model provider"]
```

Android runs inventory operations directly on the device without a PHP server. The Windows installer bundles PHP and the embedded browser runtime, so users can run the app without frontend development tools.

## Quick start

### Use an installer

The Android ARM64 APK, offline guide and tagged source are in `dist/v1.21.0/`. The Windows x64 MSI and local HTML preview remain in `dist/v1.20.0/`.

- **Windows** requires 64-bit Windows 10 or 11 and .NET Framework 4.8. Close the running app before launching the MSI to upgrade.
- **Android** requires Android 8.0 or later on an ARM64 device. To upgrade in place, install an APK signed with the same key as the existing app.

The `dist/` directory is excluded from Git and source archives. This repository lists local release paths only. See the [release directory guide](docs/DISTRIBUTIONS.md) for file details and the [user guide](docs/USER-GUIDE.md) for first steps.

### Run the web app from source

You'll need **PHP 8.1 or later** with **PDO SQLite**. Excel order imports also require the zip, XMLReader, and SimpleXML extensions. The repository includes the built frontend in `public/app/`. You can start the app without installing Composer dependencies or rebuilding the frontend.

From the repository root on Linux or WSL, run **one** of these commands.

```bash
# Try the app with a separate set of demo data
./start-preview.sh

# Or use your own household database, initially empty
./start.sh
```

Both scripts use port 8080 on your computer. Open the **full URL printed in the terminal**. It includes the owner token for this session, so keep it private. Press Ctrl+C to stop the server.

Demo changes persist in `data/preview/` between runs. The regular database defaults to `data/household.db`. Set `HOME_INVENTORY_DATA` to choose a different data directory for regular use. Set `HOME_INVENTORY_TIMEZONE` to change the default time zone from `Asia/Shanghai`.

### Develop the frontend

Install Node.js and npm using versions compatible with the project's Vite version. Keep the PHP server running. In a second terminal, start at the repository root and run the following commands.

```bash
cd web
npm ci
npm run dev
```

The Vite development server forwards API requests to `127.0.0.1:8080`. To build the frontend, run this command from the **repository root**.

```bash
npm --prefix web run build
```

The build writes to `public/app/`. After changing native integrations or platform-specific logic, rebuild the installer for the affected platform as well.

## Data and privacy

| Environment | Default storage location |
|---|---|
| Running from source | `data/` in the repository, with demo data in `data/preview/` |
| Installed Windows app | `%LOCALAPPDATA%\HomeInventory\data` |
| Portable Windows app | `data/` in the application directory |
| Android | Private internal app storage |

Uninstalling the Windows app keeps household data by default. A full household backup includes items, photos, checklists, archived records, and activity history. AI connections, chats, and preference profiles stay on each device and are excluded from household backups and device transfers.

The app stores household data locally. When you enable AI features, the app sends the relevant request content to your configured model provider. Source archives, standard installers, and release logs exclude personal databases, API keys, and signing passwords.

## Development and testing

### Repository layout

```text
web/src/           Shared frontend and AI interactions
server/            PHP backend, household data model, and API
public/app/        Prebuilt frontend
desktop/windows/   Windows launcher, desktop window, and native integrations
web/android/       Android project and native Kotlin implementation
skills/            Source for built-in household organization skills
scripts/           Build, export, and demo data tools
test/              Backend, frontend, native, and installer checks
docs/              User guides, development principles, and release history
```

### Basic checks

Run these commands from the repository root.

```bash
python3 test/api.py
python3 test/order_import.py
python3 test/store.py
npm --prefix web run typecheck
```

Browser, Windows desktop, installer, and Android checks require platform-specific tools. The Windows scripts use existing Windows and WSL tools with isolated test data. Android builds require the appropriate SDK, JDK, and tool caches. Release builds also require signing credentials. Personal signing keys and local build inputs are excluded from the source tree.

See the [build and test guide](docs/BUILDING.md) for full commands, offline build options, and test environments. The [v1.21.0 release notes](docs/V1.21.0.md) describe Android test coverage and limitations. You can also run the web app from source on macOS or Linux with the required dependencies.

## Documentation and contributions

The following guides are in Simplified Chinese.

- The [user guide](docs/USER-GUIDE.md) covers daily tasks, AI examples, backups, and device transfers.
- The [AI connection guide](docs/AI-CONNECTION-GUIDE.md) explains endpoints, API keys, model catalogs, and connection issues.
- The [development history](docs/DEVELOPMENT-HISTORY.md) tracks features, decisions, and releases.
- The [project rules](AGENTS.md) and [development principles](docs/DEVELOPMENT-PRINCIPLES.md) cover project direction, testing, and commit conventions.
- The [development status](docs/AI-CONTEXT.md) summarizes current work and known limitations.

When reporting an issue, include the app version, platform, steps to reproduce, and error messages. Remove personal data and credentials before posting. Read the project rules before changing code and test the affected features. Each release requires a commit with the code, tests, and documentation, plus an annotated Git tag.

## License and origins

Home Inventory is available under the [MIT License](LICENSE). See [LICENSE.md](LICENSE.md) and [licenses/](licenses/) for additional notices. Third-party components retain their respective licenses.

Earlier release notes and Git history document the project's origins and references. The current app uses the interface and inventory logic in this repository. It runs independently of any previous Grocy installation or database.
