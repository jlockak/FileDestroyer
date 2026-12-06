#pragma once
#include <QStringList>
#include <QHash>
#include <QVariantMap>
#include <atomic>
#include <functional>

struct EmptyDirResult {
    QStringList paths;
    QHash<QString, QVariantMap> identities;
    QStringList errors;
    quint64 errorCount = 0;
    quint64 directoriesScanned = 0;
};
EmptyDirResult scanEmptyDirectories(const QString &path, const std::atomic_bool &cancelled,
                                   const std::function<void(quint64)> &progress = {});
