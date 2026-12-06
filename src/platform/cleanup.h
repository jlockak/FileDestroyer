#pragma once
#include <QList>
#include <QString>
#include <QVariantMap>

struct CleanupTarget {
    QString path;
    bool emptyOnly = false;
    QVariantMap identity;
};
struct CleanupOutcome {
    QString path;
    QString error;
};
QVariantMap captureIdentity(const QString &path);
QList<CleanupOutcome> cleanupTargets(QList<CleanupTarget> targets, bool permanent);
