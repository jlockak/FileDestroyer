#include "revealpath.h"
#include <QDesktopServices>
#include <QDir>
#include <QFileInfo>
#include <QProcess>
#include <QUrl>

bool revealPath(const QString &path, QString &error)
{
    error.clear();
    const QFileInfo info(path);
    if (path.isEmpty() || !info.exists()) {
        error = QObject::tr("The item no longer exists.");
        return false;
    }
    const QString absolute = info.absoluteFilePath();
#ifdef Q_OS_WIN
    const bool opened = QProcess::startDetached(QStringLiteral("explorer.exe"),
        {QStringLiteral("/select,") + QDir::toNativeSeparators(absolute)});
#elif defined(Q_OS_MACOS)
    const bool opened = QProcess::startDetached(QStringLiteral("open"), {QStringLiteral("-R"), absolute});
#else
    const QString folder = info.isDir() ? absolute : info.absolutePath();
    const bool opened = QDesktopServices::openUrl(QUrl::fromLocalFile(folder));
#endif
    if (!opened) error = QObject::tr("Could not open the file manager.");
    return opened;
}
