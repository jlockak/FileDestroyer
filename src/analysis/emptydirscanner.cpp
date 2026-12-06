#include "emptydirscanner.h"
#include "platform/nativepath.h"
#include "platform/cleanup.h"
#include <QDir>
#include <QElapsedTimer>
#include <QObject>
#include <algorithm>
#include <filesystem>
#include <system_error>
#include <vector>
#ifdef Q_OS_WIN
#define NOMINMAX
#include <windows.h>
#endif

namespace {
struct Context {
    const std::atomic_bool &cancelled;
    const std::function<void(quint64)> &progress;
    EmptyDirResult result;
    QElapsedTimer timer;
};
void recordError(Context &context, const std::filesystem::path &path, const QString &reason)
{
    ++context.result.errorCount;
    context.result.errors.append(QStringLiteral("%1: %2").arg(qtPath(path), reason));
}
struct DirectoryEntry {
    std::filesystem::path path;
    size_t parent = 0;
    bool empty = true;
    QVariantMap identity;
};
void scanDirectories(const std::filesystem::path &root, Context &context)
{
    std::vector<DirectoryEntry> entries{{root, 0, true, {}}};
    for (size_t position = 0; position < entries.size() && !context.cancelled.load(); ++position) {
        const auto path = entries[position].path;
        std::error_code error;
        const auto status = std::filesystem::symlink_status(path, error);
        if (error || !std::filesystem::exists(status)) {
            recordError(context, path, error ? QString::fromLocal8Bit(error.message().c_str()) : QObject::tr("Folder no longer exists"));
            entries[position].empty = false;
            continue;
        }
        if (std::filesystem::is_symlink(status) || !std::filesystem::is_directory(status)) {
            if (position == 0) recordError(context, path, QObject::tr("The selected path is not a directory"));
            entries[position].empty = false;
            continue;
        }
#ifdef Q_OS_WIN
        const DWORD attributes = GetFileAttributesW(path.c_str());
        if (attributes == INVALID_FILE_ATTRIBUTES || (attributes & FILE_ATTRIBUTE_REPARSE_POINT)) {
            if (attributes == INVALID_FILE_ATTRIBUTES) recordError(context, path, QObject::tr("Unable to read file attributes (error %1)").arg(GetLastError()));
            else if (position == 0) recordError(context, path, QObject::tr("The selected folder is a reparse point"));
            entries[position].empty = false;
            continue;
        }
#endif
        entries[position].identity = captureIdentity(qtPath(path));
        if (entries[position].identity.isEmpty()) {
            recordError(context, path, QObject::tr("Could not identify the folder"));
            entries[position].empty = false;
            continue;
        }
        ++context.result.directoriesScanned;
        if (context.progress && context.timer.elapsed() >= 150) {
            context.progress(context.result.directoriesScanned);
            context.timer.restart();
        }
        std::filesystem::directory_iterator iterator(path, error), end;
        if (error) {
            recordError(context, path, QString::fromLocal8Bit(error.message().c_str()));
            entries[position].empty = false;
            continue;
        }
        while (iterator != end && !context.cancelled.load()) {
            const auto child = iterator->path();
            const auto childStatus = iterator->symlink_status(error);
            if (error) {
                recordError(context, child, QString::fromLocal8Bit(error.message().c_str()));
                entries[position].empty = false;
                error.clear();
            } else if (!std::filesystem::is_directory(childStatus) || std::filesystem::is_symlink(childStatus)) {
                entries[position].empty = false;
            } else {
                entries.push_back({child, position, true, {}});
            }
            iterator.increment(error);
            if (error) {
                recordError(context, path, QString::fromLocal8Bit(error.message().c_str()));
                entries[position].empty = false;
                break;
            }
        }
    }
    if (context.cancelled.load()) return;
    for (size_t count = entries.size(); count > 0; --count) {
        auto &entry = entries[count - 1];
        const QString folder = qtPath(entry.path);
        if (entry.empty && captureIdentity(folder) != entry.identity) {
            recordError(context, entry.path, QObject::tr("Folder changed while scanning"));
            entry.empty = false;
        }
        if (count > 1 && entry.empty) {
            context.result.paths.append(folder);
            context.result.identities.insert(folder, entry.identity);
        } else if (count > 1) {
            entries[entry.parent].empty = false;
        }
    }
}

}
EmptyDirResult scanEmptyDirectories(const QString &path, const std::atomic_bool &cancelled,
                                   const std::function<void(quint64)> &progress)
{
    Context context{cancelled, progress};
    context.timer.start();
    scanDirectories(nativePath(QDir(path).absolutePath()), context);
    std::sort(context.result.paths.begin(), context.result.paths.end());
    return context.result;
}
