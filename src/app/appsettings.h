#pragma once
#include <QJsonObject>
#include <functional>
#include <QString>

class AppSettings {
public:
    explicit AppSettings(QString path = defaultPath());
    static QString defaultPath();
    bool read(QJsonObject &settings, QString &error) const;
    bool setValue(const QString &key, const QJsonValue &value, QString &error) const;
    bool setValues(const QJsonObject &values, QString &error) const;
    bool addFavorite(const QString &name, const QString &path, QString &error) const;
    bool removeFavorite(const QString &path, QString &error) const;
private:
    bool update(const std::function<bool(QJsonObject &, QString &)> &change, QString &error) const;
    QString path_;
};
