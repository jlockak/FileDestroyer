#include "favoriteprobe.h"
#include <QFileInfo>
#include <QStorageInfo>
#include <QThread>

FavoriteLocation inspectFavorite(const QString &path)
{
    FavoriteLocation result;
    if (path.isEmpty() || !QFileInfo(path).isDir()) return result;
    result.online = true;
    const QStorageInfo storage(path);
    if (storage.isValid() && storage.isReady() && storage.bytesTotal() > 0 && storage.bytesAvailable() >= 0) {
        result.total = storage.bytesTotal();
        result.available = storage.bytesAvailable();
    }
    return result;
}
FavoriteProbe::FavoriteProbe(QStringList paths, FavoriteInspector inspector)
    : paths_(std::move(paths)), inspector_(std::move(inspector)) {}
void FavoriteProbe::run()
{
    for (const QString &path : paths_) {
        const auto result = inspector_(path);
        emit checked(path, result.online, result.total, result.available);
    }
    emit finished();
}
FavoriteProbeController::FavoriteProbeController(QObject *parent, FavoriteInspector inspector)
    : QObject(parent), inspector_(std::move(inspector)) {}
void FavoriteProbeController::refresh(const QStringList &paths)
{
    ++generation_;
    pending_.clear();
    for (const auto &path : paths)
        if (!pending_.contains(path)) pending_.enqueue(path);
    startPending();
}
void FavoriteProbeController::startPending()
{
    constexpr int maximumConcurrent = 4;
    while (active_ < maximumConcurrent && !pending_.isEmpty()) {
        const QString path = pending_.dequeue();
        const quint64 generation = generation_;
        auto *thread = new QThread;
        auto *worker = new FavoriteProbe({path}, inspector_);
        worker->moveToThread(thread);
        ++active_;
        connect(thread, &QThread::started, worker, &FavoriteProbe::run);
        connect(worker, &FavoriteProbe::checked, this, [this, generation](const QString &checkedPath, bool online, qint64 total, qint64 available) {
            if (generation == generation_) emit checked(checkedPath, online, total, available);
        });
        connect(worker, &FavoriteProbe::finished, thread, &QThread::quit, Qt::DirectConnection);
        connect(thread, &QThread::finished, worker, &QObject::deleteLater);
        connect(thread, &QThread::finished, this, [this] {
            --active_;
            startPending();
        });
        connect(thread, &QThread::finished, thread, &QObject::deleteLater);
        thread->start();
    }
}
