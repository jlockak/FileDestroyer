#include "appsettings.h"
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonParseError>
#include <QLockFile>
#include <QSaveFile>

AppSettings::AppSettings(QString path) : path_(std::move(path)) {}
QString AppSettings::defaultPath()
{
    QString base = qEnvironmentVariable("APPDATA");
    if (base.isEmpty()) base = QDir::homePath();
    return QDir(base).filePath(QStringLiteral("FileDestroyer/disk_analyzer_config.json"));
}
bool AppSettings::read(QJsonObject &settings, QString &error) const
{
    error.clear();
    settings = {};
    QFile file(path_);
    if (!file.exists()) return true;
    if (!file.open(QIODevice::ReadOnly)) { error = file.errorString(); return false; }
    const QByteArray content = file.readAll();
    if (file.error() != QFileDevice::NoError) { error = file.errorString(); return false; }
    QJsonParseError parse;
    const auto document = QJsonDocument::fromJson(content, &parse);
    if (parse.error != QJsonParseError::NoError || !document.isObject()) {
        error = QObject::tr("Invalid configuration file: %1").arg(parse.error == QJsonParseError::NoError ? QObject::tr("expected an object") : parse.errorString());
        return false;
    }
    settings = document.object();
    return true;
}
bool AppSettings::update(const std::function<bool(QJsonObject &, QString &)> &change, QString &error) const
{
    const QString directory = QFileInfo(path_).absolutePath();
    if (!QDir().mkpath(directory)) { error = QObject::tr("Could not create settings directory %1").arg(directory); return false; }
    QLockFile lock(path_ + QStringLiteral(".lock"));
    if (!lock.tryLock(1000)) { error = QObject::tr("Could not lock the settings file"); return false; }
    QJsonObject settings;
    if (!read(settings, error)) return false;
    if (!change(settings, error)) return false;
    QSaveFile file(path_);
    if (!file.open(QIODevice::WriteOnly)) { error = file.errorString(); return false; }
    const QByteArray data = QJsonDocument(settings).toJson();
    if (file.write(data) != data.size() || !file.commit()) { error = file.errorString(); return false; }
    return true;
}
bool AppSettings::setValue(const QString &key, const QJsonValue &value, QString &error) const
{
    return update([&](QJsonObject &settings, QString &) { settings.insert(key, value); return true; }, error);
}
bool AppSettings::setValues(const QJsonObject &values, QString &error) const
{
    return update([&](QJsonObject &settings, QString &) {
        for (auto it = values.constBegin(); it != values.constEnd(); ++it) settings.insert(it.key(), it.value());
        return true;
    }, error);
}
bool AppSettings::addFavorite(const QString &name, const QString &path, QString &error) const
{
    return update([&](QJsonObject &settings, QString &message) {
        const auto value = settings.value(QStringLiteral("favorites"));
        if (!value.isUndefined() && !value.isArray()) { message = QObject::tr("Favorites in the settings file are invalid"); return false; }
        auto favorites = value.toArray();
        for (const auto &entry : favorites) if (entry.toObject().value(QStringLiteral("path")).toString() == path) return true;
        favorites.append(QJsonObject{{QStringLiteral("name"), name}, {QStringLiteral("path"), path}});
        settings.insert(QStringLiteral("favorites"), favorites);
        return true;
    }, error);
}
bool AppSettings::removeFavorite(const QString &path, QString &error) const
{
    return update([&](QJsonObject &settings, QString &message) {
        const auto value = settings.value(QStringLiteral("favorites"));
        if (!value.isUndefined() && !value.isArray()) { message = QObject::tr("Favorites in the settings file are invalid"); return false; }
        QJsonArray kept;
        for (const auto &entry : value.toArray())
            if (entry.toObject().value(QStringLiteral("path")).toString() != path) kept.append(entry);
        settings.insert(QStringLiteral("favorites"), kept);
        return true;
    }, error);
}
