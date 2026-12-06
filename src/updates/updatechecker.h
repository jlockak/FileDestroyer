#pragma once
#include <QObject>
#include <QString>
#include <atomic>
#include <functional>

struct UpdateCheckResult {
    QString latestVersion;
    QString updateType;
    QString target;
    QString file;
    QString error;
    bool available = false;
};
Q_DECLARE_METATYPE(UpdateCheckResult)

struct StagedUpdate {
    QString path;
    QString error;
};
StagedUpdate stageInstaller(const QString &folder, const UpdateCheckResult &update,
                            const std::atomic_bool *cancelled = nullptr,
                            const std::function<void(qint64, qint64)> &progress = {});
bool launchInstaller(const QString &path, const QString &updateFolder, QString &error);

UpdateCheckResult checkUpdate(const QString &folder, const QString &currentVersion);

class UpdateCheckWorker : public QObject {
    Q_OBJECT
public:
    UpdateCheckWorker(QString folder, QString currentVersion);
public slots:
    void run();
signals:
    void finished(const UpdateCheckResult &result);
private:
    QString folder_;
    QString currentVersion_;
};
