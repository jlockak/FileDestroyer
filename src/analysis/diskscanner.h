#pragma once

#include "disknode.h"
#include <QList>
#include <QMap>
#include <QStringList>
#include <atomic>
#include <functional>

struct ScanNodeUpdate {
    QString parentPath;
    std::shared_ptr<DiskNode> node;
};

struct ScanResult {
    std::shared_ptr<DiskNode> root;
    QMap<QString, quint64> categories;
    QStringList errors;
    quint64 errorCount = 0;
    quint64 entriesScanned = 0;
};

QString fileCategory(const QString &path);
void addUnaccountedSpace(const std::shared_ptr<DiskNode> &root, quint64 volumeUsed);
ScanResult scanDirectory(const QString &path, const std::atomic_bool &cancelled,
                         const std::function<void(quint64)> &progress = {},
                         const std::function<void(const QList<ScanNodeUpdate> &)> &batch = {});
