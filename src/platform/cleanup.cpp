#include "cleanup.h"
#include "nativepath.h"
#include <QDir>
#include <QDateTime>
#include <QFile>
#include <QFileInfo>
#include <algorithm>
#ifdef Q_OS_UNIX
#include <sys/stat.h>
#endif
#ifdef Q_OS_WIN
#define NOMINMAX
#include <windows.h>
#endif

QVariantMap captureIdentity(const QString &path)
{
    QVariantMap identity;
#ifdef Q_OS_UNIX
    struct stat info {};
    if (::lstat(nativePath(path).c_str(), &info) != 0 || (!S_ISDIR(info.st_mode) && !S_ISREG(info.st_mode))) return identity;
    identity.insert("device", QVariant::fromValue(quint64(info.st_dev)));
    identity.insert("fileId", QVariant::fromValue(quint64(info.st_ino)));
    identity.insert("directory", bool(S_ISDIR(info.st_mode)));
#elif defined(Q_OS_WIN)
    const auto native = nativePath(path);
    HANDLE handle = CreateFileW(native.c_str(), 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                                OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS, nullptr);
    if (handle == INVALID_HANDLE_VALUE) return identity;
    BY_HANDLE_FILE_INFORMATION info{};
    const bool valid = GetFileInformationByHandle(handle, &info) && !(info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT);
    CloseHandle(handle);
    if (!valid) return identity;
    identity.insert("device", QVariant::fromValue(quint64(info.dwVolumeSerialNumber)));
    identity.insert("fileId", QVariant::fromValue((quint64(info.nFileIndexHigh) << 32) | info.nFileIndexLow));
    identity.insert("directory", bool(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY));
#else
    Q_UNUSED(path);
#endif
    if (!identity.isEmpty() && !identity.value("directory").toBool()) {
        const QFileInfo file(path);
        identity.insert("size", file.size());
        identity.insert("modified", file.lastModified().toMSecsSinceEpoch());
    }
    return identity;
}
namespace {
bool containsPath(const QString &parent, const QString &child)
{
#ifdef Q_OS_WIN
    constexpr auto sensitivity = Qt::CaseInsensitive;
#else
    constexpr auto sensitivity = Qt::CaseSensitive;
#endif
    const QString prefix = parent.endsWith(QLatin1Char('/')) ? parent : parent + QLatin1Char('/');
    return child.startsWith(prefix, sensitivity);
}
}
QList<CleanupOutcome> cleanupTargets(QList<CleanupTarget> targets, bool permanent)
{
    std::sort(targets.begin(), targets.end(), [](const auto &a, const auto &b) { return a.path.size() > b.path.size(); });
    QList<CleanupOutcome> outcomes;
    for (const auto &target : targets) {
        CleanupOutcome outcome{target.path, {}};
        for (const auto &previous : outcomes) {
            if (!previous.error.isEmpty() && containsPath(target.path, previous.path)) {
                outcome.error = QObject::tr("A queued item inside this folder could not be removed.");
                break;
            }
        }
        if (!outcome.error.isEmpty()) { outcomes.append(outcome); continue; }
        const QVariantMap current = captureIdentity(target.path);
        if (target.identity.isEmpty() || current != target.identity) {
            outcome.error = QObject::tr("The item is missing, inaccessible, or has been replaced since it was queued.");
        } else if (target.emptyOnly && !current.value("directory").toBool()) {
            outcome.error = QObject::tr("The queued empty folder is no longer a folder.");
        } else if (target.emptyOnly && !permanent) {
            std::error_code error;
            const bool empty = std::filesystem::is_empty(nativePath(target.path), error);
            if (error) outcome.error = QString::fromLocal8Bit(error.message().c_str());
            else if (!empty) outcome.error = QObject::tr("The folder is no longer empty.");
            else {
                QFile file(target.path);
                if (!file.moveToTrash()) outcome.error = file.errorString();
            }
        } else if (!permanent) {
            QFile file(target.path);
            if (!file.moveToTrash()) outcome.error = file.errorString();
        } else if (target.emptyOnly) {
            if (!QDir().rmdir(target.path)) outcome.error = QObject::tr("Could not remove the folder. It may no longer be empty.");
        } else if (current.value("directory").toBool()) {
            if (!QDir(target.path).removeRecursively()) outcome.error = QObject::tr("Could not remove all folder contents. Some items may have been deleted.");
        } else {
            QFile file(target.path);
            if (!file.remove()) outcome.error = file.errorString();
        }
        outcomes.append(outcome);
    }
    return outcomes;
}
