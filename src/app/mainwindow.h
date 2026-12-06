#pragma once
#include <QMainWindow>
#include <QMap>
#include "appsettings.h"
#include "updates/updatechecker.h"
#include <QPersistentModelIndex>
#include <atomic>
#include <memory>

struct DiskTree;
class DiskModel;
class DriveCardDelegate;
class DuplicateCheck;
class FavoriteProbeController;
class QueueModel;
class OtherItemsModel;
class QThread;
class QStandardItemModel;
namespace Ui { class MainWindow; }

class MainWindow : public QMainWindow {
    Q_OBJECT
public:
    explicit MainWindow(QWidget *parent = nullptr);
    ~MainWindow() override;
protected:
    bool eventFilter(QObject *object, QEvent *event) override;
private:
    void resizeDriveGrid();
    void updatePathLabel();
    void reportErrors(const QStringList &errors);
    void chooseFolder();
    void startScan(const QString &path);
    void executeCleanup(bool permanent);
    void applyRemovedPaths(const QStringList &paths);
    void updateQueueButtons();
    void updateDuplicateCheckControls();
    void cancelDuplicateCheck();
    void showDirectory(const QModelIndex &index);
    void showOther(const QModelIndex &index);
    void displayDirectory(const QModelIndex &index, bool other);
    void setContentsModel(QAbstractItemModel *model);
    void setDark(bool dark);
    void refreshDrives();
    void checkForUpdates();
    void installUpdate();
    std::unique_ptr<Ui::MainWindow> ui_;
    AppSettings settings_;
    QStandardItemModel *drivesModel_;
    DriveCardDelegate *driveCardDelegate_;
    FavoriteProbeController *favoriteProbe_;
    DiskModel *diskModel_;
    OtherItemsModel *otherModel_;
    QueueModel *queueModel_;
    DuplicateCheck *duplicateCheck_;
    QPersistentModelIndex current_;
    QPersistentModelIndex otherParent_;
    bool showingOther_ = false;
    QMap<QString, quint64> categories_;
    std::shared_ptr<DiskTree> scannedTree_;
    QThread *worker_ = nullptr;
    std::shared_ptr<std::atomic_bool> cancelled_;
    qsizetype reportedErrorCount_ = 0;
    bool dark_ = true;
    bool autoCheckDuplicates_ = false;
    bool updateCheckActive_ = false;
    quint64 updateGeneration_ = 0;
    QString updatePath_;
    QString nextScanPath_;
    QString completedScanStatus_;
    UpdateCheckResult availableUpdate_;
};
