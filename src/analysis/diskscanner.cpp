#include "diskscanner.h"
#include "platform/nativepath.h"
#include "platform/cleanup.h"

#include <QDir>
#include <QElapsedTimer>
#include <QFileInfo>
#include <QHash>
#include <QStorageInfo>
#include <algorithm>
#include <filesystem>
#include <set>
#include <system_error>
#include <cerrno>
#include <cstring>

#ifdef Q_OS_UNIX
#include <sys/stat.h>
#endif
#ifdef Q_OS_LINUX
#include <fcntl.h>
#include <linux/btrfs.h>
#include <sys/ioctl.h>
#include <unistd.h>
#endif
#ifdef Q_OS_WIN
#define NOMINMAX
#include <windows.h>
#endif

QString fileCategory(const QString &path)
{
    static const QHash<QString, QString> categories = [] {
        QHash<QString, QString> result;
        const auto add = [&result](const QString &category, const QString &extensions) {
            for (const auto &extension : extensions.split(QLatin1Char(' '))) result.insert(extension, category);
        };
        add(QStringLiteral("Video"), QStringLiteral("mp4 mkv avi mov wmv flv webm"));
        add(QStringLiteral("Audio"), QStringLiteral("mp3 wav flac aac ogg m4a"));
        add(QStringLiteral("Image"), QStringLiteral("jpg jpeg png gif bmp webp svg tiff"));
        add(QStringLiteral("Document"), QStringLiteral("pdf doc docx xls xlsx ppt pptx txt csv rtf"));
        add(QStringLiteral("Archive"), QStringLiteral("zip rar 7z tar gz bz2 iso"));
        add(QStringLiteral("Executable"), QStringLiteral("exe msi apk app dmg pkg deb rpm sh bat"));
        add(QStringLiteral("Code"), QStringLiteral("py js ts html css json xml c cpp h java cs php rb go rs swift"));
        return result;
    }();
    const QFileInfo info(path);
    const QString name = info.fileName();
    if (name.startsWith(QLatin1Char('.')) && name.indexOf(QLatin1Char('.'), 1) < 0)
        return QStringLiteral("Other");
    return categories.value(info.suffix().toLower(), QStringLiteral("Other"));
}

namespace {
struct ScanContext {
    const std::atomic_bool &cancelled;
    const std::function<void(quint64)> &progress;
    ScanResult result;
    QElapsedTimer progressTimer;
#ifdef Q_OS_UNIX
    std::set<dev_t> scanDevices;
    std::set<std::pair<dev_t, ino_t>> visited;
#endif
#ifdef Q_OS_LINUX
    QByteArray btrfsId;
#endif
};

#ifdef Q_OS_LINUX
QByteArray btrfsFilesystemId(const std::filesystem::path &path)
{
    const int fd = ::open(path.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return {};
    struct btrfs_ioctl_fs_info_args info {};
    const int result = ::ioctl(fd, BTRFS_IOC_FS_INFO, &info);
    ::close(fd);
    if (result < 0) return {};
    return QByteArray(reinterpret_cast<const char *>(info.fsid), sizeof(info.fsid));
}
#endif

void reportError(ScanContext &context, const QString &path, const QString &message)
{
    ++context.result.errorCount;
    context.result.errors.append(QStringLiteral("%1: %2").arg(path, message));
}

std::shared_ptr<DiskNode> scanNode(const std::filesystem::path &path, ScanContext &context, bool root = false)
{
    if (context.cancelled.load()) return {};
    const QString name = qtPath(path);
    std::error_code error;
    const auto status = std::filesystem::symlink_status(path, error);
    if (error || !std::filesystem::exists(status)) {
        reportError(context, name, error ? QString::fromLocal8Bit(error.message().c_str()) : QObject::tr("Path no longer exists"));
        return {};
    }
    if (std::filesystem::is_symlink(status)) {
        if (root) reportError(context, name, QObject::tr("The selected folder is a symbolic link"));
        return {};
    }
#ifdef Q_OS_WIN
    DWORD attributes = GetFileAttributesW(path.c_str());
    if (attributes == INVALID_FILE_ATTRIBUTES) {
        reportError(context, name, QObject::tr("Unable to read file attributes (error %1)").arg(GetLastError()));
        return {};
    }
    if (attributes & FILE_ATTRIBUTE_REPARSE_POINT) {
        if (root) reportError(context, name, QObject::tr("The selected folder is a reparse point"));
        return {};
    }
#endif
    const bool directory = std::filesystem::is_directory(status);
    if (!directory && !std::filesystem::is_regular_file(status)) return {};
    if (root && !directory) {
        reportError(context, name, QObject::tr("The selected path is not a directory"));
        return {};
    }
#ifdef Q_OS_UNIX
    struct stat metadata {};
    if (lstat(path.c_str(), &metadata) != 0) {
        reportError(context, name, QString::fromLocal8Bit(strerror(errno)));
        return {};
    }
    if (S_ISLNK(metadata.st_mode) || (directory && !S_ISDIR(metadata.st_mode)) ||
        (!directory && !S_ISREG(metadata.st_mode))) {
        reportError(context, name, QObject::tr("File type changed while scanning"));
        return {};
    }
    if (root) {
        context.scanDevices.insert(metadata.st_dev);
#ifdef Q_OS_LINUX
        context.btrfsId = btrfsFilesystemId(path);
#endif
    } else if (!context.scanDevices.contains(metadata.st_dev)) {
#ifdef Q_OS_LINUX
        // Btrfs subvolumes have distinct device numbers even on the same filesystem.
        if (!directory || context.btrfsId.isEmpty() || btrfsFilesystemId(path) != context.btrfsId)
            return {};
        context.scanDevices.insert(metadata.st_dev);
#else
        return {};
#endif
    }
    if (metadata.st_ino && !context.visited.emplace(metadata.st_dev, metadata.st_ino).second) return {};
#endif
    auto node = std::make_shared<DiskNode>();
    node->path = name;
    node->name = QFileInfo(name).fileName();
    if (node->name.isEmpty()) node->name = name;
    node->directory = directory;
    node->identity = captureIdentity(name);
#ifdef Q_OS_UNIX
    if (node->identity.value("device").toULongLong() != quint64(metadata.st_dev) ||
        node->identity.value("fileId").toULongLong() != quint64(metadata.st_ino))
        node->identity.clear();
#endif
    ++context.result.entriesScanned;
    if (context.progress && context.progressTimer.elapsed() >= 150) {
        context.progress(context.result.entriesScanned);
        context.progressTimer.restart();
    }
    if (!directory) {
#ifdef Q_OS_UNIX
        node->logicalSize = static_cast<quint64>(qMax<qint64>(0, metadata.st_size));
        node->size = static_cast<quint64>(qMax<qint64>(0, metadata.st_blocks)) * 512;
#else
        node->logicalSize = static_cast<quint64>(std::filesystem::file_size(path, error));
        if (error) {
            reportError(context, name, QString::fromLocal8Bit(error.message().c_str()));
            return {};
        }
        node->size = node->logicalSize;
#endif
        context.result.categories[fileCategory(name)] += node->size;
        return node;
    }
    return node;
}
}

void addUnaccountedSpace(const std::shared_ptr<DiskNode> &root, quint64 volumeUsed)
{
    constexpr quint64 minimumUnaccounted = 50ULL * 1024 * 1024;
    if (!root || volumeUsed <= root->size || volumeUsed - root->size <= minimumUnaccounted) return;
    auto node = std::make_shared<DiskNode>();
    node->name = QObject::tr("Inaccessible / System Space");
    node->size = volumeUsed - root->size;
    node->inaccessible = true;
    node->synthetic = true;
    root->size += node->size;
    root->children.push_back(std::move(node));
    std::sort(root->children.begin(), root->children.end(), largestDiskNodeFirst);
}

ScanResult scanDirectory(const QString &path, const std::atomic_bool &cancelled,
                         const std::function<void(quint64)> &progress,
                         const std::function<void(const QList<ScanNodeUpdate> &)> &batch)
{
    ScanContext context{cancelled, progress};
    context.progressTimer.start();
    for (const QString &category : {QStringLiteral("Video"), QStringLiteral("Audio"),
                                    QStringLiteral("Image"), QStringLiteral("Document"),
                                    QStringLiteral("Archive"), QStringLiteral("Executable"),
                                    QStringLiteral("Code"), QStringLiteral("Other")})
        context.result.categories.insert(category, 0);
    context.result.root = scanNode(nativePath(QDir(path).absolutePath()), context, true);
    struct DirectoryEntry {
        std::shared_ptr<DiskNode> node;
        size_t parent;
    };
    std::vector<DirectoryEntry> directories;
    QList<ScanNodeUpdate> updates;
    QElapsedTimer batchTimer;
    batchTimer.start();
    if (context.result.root) directories.push_back({context.result.root, 0});
    for (size_t position = 0; position < directories.size() && !cancelled.load(); ++position) {
        const auto current = directories[position].node;
        std::error_code error;
        std::filesystem::directory_iterator iterator(nativePath(current->path), error), end;
        if (error) {
            current->inaccessible = true;
            reportError(context, current->path, QString::fromLocal8Bit(error.message().c_str()));
            if (position == 0) context.result.root.reset();
            continue;
        }
        bool complete = true;
        while (iterator != end && !cancelled.load()) {
            auto child = scanNode(iterator->path(), context);
            if (child) {
                current->children.push_back(child);
                if (batch) {
                    updates.append({current->path, std::make_shared<DiskNode>(*child)});
                    if (updates.size() >= 256 || batchTimer.elapsed() >= 200) {
                        batch(updates);
                        updates.clear();
                        batchTimer.restart();
                    }
                }
                if (child->directory) directories.push_back({child, position});
                else {
                    current->size += child->size;
                    current->logicalSize += child->logicalSize;
                }
            } else complete = false;
            iterator.increment(error);
            if (error) {
                current->inaccessible = true;
                complete = false;
                reportError(context, current->path, QString::fromLocal8Bit(error.message().c_str()));
                break;
            }
        }
        current->contentsComplete = complete && !cancelled.load();
    }
    if (batch && !updates.isEmpty() && !cancelled.load()) batch(updates);
    for (size_t count = directories.size(); count > 0; --count) {
        auto &entry = directories[count - 1];
        updateEmptyTree(*entry.node);
        std::sort(entry.node->children.begin(), entry.node->children.end(), largestDiskNodeFirst);
        if (count > 1) {
            auto &parent = directories[entry.parent].node;
            parent->size += entry.node->size;
            parent->logicalSize += entry.node->logicalSize;
        }
    }
    if (context.result.root && !cancelled.load()) {
        const QStorageInfo volume(context.result.root->path);
#ifdef Q_OS_WIN
        constexpr auto sensitivity = Qt::CaseInsensitive;
#else
        constexpr auto sensitivity = Qt::CaseSensitive;
#endif
        const bool isVolumeRoot = QDir::cleanPath(volume.rootPath()).compare(QDir::cleanPath(context.result.root->path), sensitivity) == 0;
        if (isVolumeRoot && volume.isValid() && volume.isReady() && volume.bytesTotal() >= 0 &&
            volume.bytesAvailable() >= 0 && volume.bytesAvailable() <= volume.bytesTotal()) {
            addUnaccountedSpace(context.result.root, quint64(volume.bytesTotal() - volume.bytesAvailable()));
        }
    }
    return context.result;
}
