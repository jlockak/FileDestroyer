#pragma once
#include <QObject>
#include <QQueue>
#include <QStringList>
#include <functional>

struct FavoriteLocation {
    bool online = false;
    qint64 total = -1;
    qint64 available = -1;
};
FavoriteLocation inspectFavorite(const QString &path);
using FavoriteInspector = std::function<FavoriteLocation(const QString &)>;

class FavoriteProbe : public QObject {
    Q_OBJECT
public:
    explicit FavoriteProbe(QStringList paths, FavoriteInspector inspector = inspectFavorite);
public slots:
    void run();
signals:
    void checked(const QString &path, bool online, qint64 total, qint64 available);
    void finished();
private:
    QStringList paths_;
    FavoriteInspector inspector_;
};

class FavoriteProbeController : public QObject {
    Q_OBJECT
public:
    explicit FavoriteProbeController(QObject *parent = nullptr, FavoriteInspector inspector = inspectFavorite);
    void refresh(const QStringList &paths);
signals:
    void checked(const QString &path, bool online, qint64 total, qint64 available);
private:
    void startPending();
    FavoriteInspector inspector_;
    QQueue<QString> pending_;
    quint64 generation_ = 0;
    int active_ = 0;
};
