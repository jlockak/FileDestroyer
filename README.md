# File Destroyer

The application requires C++20, CMake 3.21 or newer and Qt Widgets 6.6.1 or newer. Qt Test is also required when tests are enabled.

## Qt Creator

Open [CMakeLists.txt](CMakeLists.txt) in Qt Creator. Select a desktop kit with Qt 6.6.1 or newer, then choose **File Destroyer Debug** or **File Destroyer Release** from the presets and build the **FileDestroyer** target. The presets also work from the command line when run from the repository root.

```sh
cmake --preset debug
cmake --build --preset debug
ctest --preset debug
```

## Source layout

| Directory | Responsibility |
| --- | --- |
| `src/app` | Entry point, main window, and application settings |
| `src/analysis` | Disk traversal, scan data, duplicate detection, and empty-folder detection |
| `src/models` | Qt models for the scan results and deletion queue |
| `src/dialogs` | Dialog controllers |
| `src/widgets` | Charts, drive cards, and item delegates |
| `src/platform` | Filesystem operations, volume probes, and file-manager integration |
| `src/updates` | Update discovery and staging |
| `ui` | Qt Designer forms and application resources |

## Command-line build

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug
cmake --build build
ctest --test-dir build --output-on-failure
./build/FileDestroyer
```

A local staging directory can be created with `cmake --install build --prefix /path/to/staging`. On Linux this stages the executable, application license, Qt libraries, and Qt plugins. `patchelf` is used when available to set plugin runtime paths. On Windows, configure with a Qt-enabled CMake environment, build with the desired configuration, and run `cmake --install build --config Release --prefix C:/path/to/staging`. The Windows install step invokes Qt deployment to collect runtime dependencies. The native build, tests, staged install, and offscreen launch have been verified on Linux with Qt 6.12.1. The Inno Setup script is `installer.iss` and expects a staged tree in `build/native-stage` unless `StageDir` is overridden. Windows staging, installer execution, upgrade migration, and Qt licensing fulfillment require validation before distribution. Qt license files are included when found; the licenses and source obligations of all bundled components still need review.

The application scans a selected folder in a background thread, displays file sizes in a sunburst and directory list, and accepts items dragged to a queue. The status shows scan progress and any errors, with details available in the error log. The landing page displays capacity cards for mounted drives and checks saved favorites for availability and capacity with up to four background checks at a time. Click a card or directory to open it. Click a directory segment to open it, or click Other to zoom into the smaller items grouped in that slice. Contents lists every item in the group. The Home, Go Up, Cancel, theme and queue removal controls are available. Selected contents and queue items can be revealed in the system file manager. File Types opens a chart and table of category sizes for the completed scan. Find Duplicates hashes matching-size files on demand and retains the verified groups for the current scan. Settings can enable a cancellable duplicate check after each scan. Empty Folders opens with the current scan’s results and can reveal, queue, or permanently delete checked folders. Use Scan Again in Empty Folders to refresh the list from disk. Favorites and the update folder use the existing FileDestroyer JSON configuration, and the Qt theme preference is saved there.

On Unix, the scan reports allocated disk space, tracks logical lengths separately, skips symbolic links and other filesystem devices, and counts hard-linked files once. On Windows, it uses logical file lengths and skips reparse points. When scanning a volume root, the chart includes reported used space that the scanner cannot attribute to files. The chart and contents are updated during scanning. The queue shows estimated scanned bytes without double-counting overlapping paths and requests confirmation for protected locations. Trash and permanent deletion operate on confirmed queue targets and remove successful results from the current scan in place. Empty-folder results are rechecked before removal or movement to trash. Overlapping selections are processed from the deepest item upward, and a failed child prevents removal of its queued ancestors. The application checks update_info.json at startup and when returning Home. The native version currently uses 1.1.30 as its release baseline. Installer updates can be staged with progress and cancellation, then launched after confirmation when the manifest includes `"target": "qt"`, `"update_type": "installer"`, and the installer filename in `"file"`. This target identifies packages made for the native application. Legacy ZIP update payloads target the Python application and require manual migration; native ZIP updates are not yet supported. Scanned sizes can become stale as files change. Windows cleanup behavior has not yet been verified.
