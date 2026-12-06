#include "updatechecker.h"
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonParseError>
#include <QVersionNumber>
#include <QFileInfo>
#include <QTemporaryDir>
#include <QProcess>
#include <QSaveFile>
#include <QDateTime>

UpdateCheckResult checkUpdate(const QString &folder, const QString &currentVersion)
{
    UpdateCheckResult result;
    if (folder.trimmed().isEmpty()) {
        result.error = QObject::tr("Enter an update folder path.");
        return result;
    }
    const QString manifestPath = QDir(folder).filePath(QStringLiteral("update_info.json"));
    QFile file(manifestPath);
    if (!file.open(QIODevice::ReadOnly)) {
        result.error = QObject::tr("Could not open %1: %2").arg(manifestPath, file.errorString());
        return result;
    }
    const QByteArray contents = file.readAll();
    if (file.error() != QFileDevice::NoError) {
        result.error = QObject::tr("Could not read %1: %2").arg(manifestPath, file.errorString());
        return result;
    }
    QJsonParseError parseError;
    const QJsonDocument document = QJsonDocument::fromJson(contents, &parseError);
    if (parseError.error != QJsonParseError::NoError || !document.isObject()) {
        result.error = QObject::tr("Invalid update manifest: %1").arg(parseError.error == QJsonParseError::NoError ? QObject::tr("expected an object") : parseError.errorString());
        return result;
    }
    const QJsonObject manifest = document.object();
    result.latestVersion = manifest.value(QStringLiteral("latest_version")).toString();
    result.updateType = manifest.value(QStringLiteral("update_type")).toString(QStringLiteral("installer"));
    result.target = manifest.value(QStringLiteral("target")).toString();
    result.file = manifest.value(QStringLiteral("file")).toString();
    qsizetype currentEnd = 0;
    qsizetype latestEnd = 0;
    const QVersionNumber current = QVersionNumber::fromString(currentVersion, &currentEnd);
    const QVersionNumber latest = QVersionNumber::fromString(result.latestVersion, &latestEnd);
    if (current.isNull() || currentEnd != currentVersion.size() || latest.isNull() || latestEnd != result.latestVersion.size()) {
        result.error = QObject::tr("The update manifest must contain a numeric latest_version.");
        return result;
    }
    result.available = QVersionNumber::compare(latest, current) > 0;
    return result;
}
StagedUpdate stageInstaller(const QString &folder, const UpdateCheckResult &update,
                            const std::atomic_bool *cancelled,
                            const std::function<void(qint64, qint64)> &progress)
{
    StagedUpdate result;
    if (!update.available || update.updateType != QStringLiteral("installer") ||
        update.target != QStringLiteral("qt") || update.file.isEmpty()) {
        result.error = QObject::tr("The manifest does not describe an available Qt installer update.");
        return result;
    }
    const QString root = QFileInfo(folder).canonicalFilePath();
    const QFileInfo source(QDir(folder).filePath(update.file));
    const QString resolved = source.canonicalFilePath();
    const QString prefix = root.endsWith(QLatin1Char('/')) ? root : root + QLatin1Char('/');
#ifdef Q_OS_WIN
    constexpr auto sensitivity = Qt::CaseInsensitive;
#else
    constexpr auto sensitivity = Qt::CaseSensitive;
#endif
    if (root.isEmpty() || QDir::isAbsolutePath(update.file) || source.isSymLink() || !source.isFile() ||
        !resolved.startsWith(prefix, sensitivity)) {
        result.error = QObject::tr("The installer path is invalid or outside the update folder.");
        return result;
    }
    QTemporaryDir temporary(QDir::tempPath() + QStringLiteral("/FileDestroyer-update-XXXXXX"));
    if (!temporary.isValid()) {
        result.error = QObject::tr("Could not create a temporary update folder.");
        return result;
    }
    const QString target = QDir(temporary.path()).filePath(source.fileName());
    QFile input(source.absoluteFilePath());
    if (!input.open(QIODevice::ReadOnly)) {
        result.error = QObject::tr("Could not open the installer: %1").arg(input.errorString());
        return result;
    }
    const qint64 expectedSize = input.size();
    const QDateTime modified = source.lastModified();
    QSaveFile output(target);
    if (!output.open(QIODevice::WriteOnly)) {
        result.error = QObject::tr("Could not prepare the installer: %1").arg(output.errorString());
        return result;
    }
    qint64 copied = 0;
    while (!input.atEnd()) {
        if (cancelled && cancelled->load()) {
            result.error = QObject::tr("Update cancelled.");
            return result;
        }
        const QByteArray chunk = input.read(256 * 1024);
        if (chunk.isEmpty() && input.error() != QFileDevice::NoError) {
            result.error = QObject::tr("Could not read the installer: %1").arg(input.errorString());
            return result;
        }
        if (output.write(chunk) != chunk.size()) {
            result.error = QObject::tr("Could not copy the installer: %1").arg(output.errorString());
            return result;
        }
        copied += chunk.size();
        if (progress) progress(copied, expectedSize);
    }
    const QFileInfo after(source.absoluteFilePath());
    if ((cancelled && cancelled->load()) || copied != expectedSize || after.size() != expectedSize ||
        after.lastModified() != modified) {
        result.error = cancelled && cancelled->load() ? QObject::tr("Update cancelled.")
                                                     : QObject::tr("The installer changed while it was being copied.");
        return result;
    }
    if (!output.commit()) {
        result.error = QObject::tr("Could not save the installer: %1").arg(output.errorString());
        return result;
    }
    auto permissions = source.permissions();
#ifndef Q_OS_WIN
    permissions |= QFileDevice::ExeOwner;
#endif
    if (!QFile::setPermissions(target, permissions)) {
        result.error = QObject::tr("Could not set installer permissions.");
        return result;
    }
    result.path = target;
    temporary.setAutoRemove(false);
    return result;
}
bool launchInstaller(const QString &path, const QString &updateFolder, QString &error)
{
    QStringList arguments;
#ifdef Q_OS_WIN
    arguments = {QStringLiteral("/VERYSILENT"), QStringLiteral("/SUPPRESSMSGBOXES"),
                 QStringLiteral("/NORESTART"), QStringLiteral("/UPDATEPATH=") + updateFolder};
#else
    Q_UNUSED(updateFolder);
#endif
    if (!QProcess::startDetached(path, arguments)) {
        error = QObject::tr("The installer could not be started.");
        return false;
    }
    error.clear();
    return true;
}
UpdateCheckWorker::UpdateCheckWorker(QString folder, QString currentVersion)
    : folder_(std::move(folder)), currentVersion_(std::move(currentVersion)) {}
void UpdateCheckWorker::run() { emit finished(checkUpdate(folder_, currentVersion_)); }
