#include "mainwindow.h"
#include "ui_MainWindow.h"
#include "ui_ContentsMenu.h"
#include "ui_FavoriteMenu.h"
#include "analysis/diskscanner.h"
#include "models/diskmodel.h"
#include "models/queuemodel.h"
#include "dialogs/filetypesdialog.h"
#include "dialogs/duplicatefilesdialog.h"
#include "dialogs/emptydirectoriesdialog.h"
#include "dialogs/settingsdialog.h"
#include "dialogs/favoritedialog.h"
#include "platform/cleanup.h"
#include "widgets/drivecarddelegate.h"
#include "platform/favoriteprobe.h"
#include "platform/revealpath.h"
#include "widgets/contentsdelegate.h"
#include "widgets/queuedelegate.h"
#include "appversion.h"
#include "dialogs/updateprogressdialog.h"
#include <QStyleHints>
#include <QFileDialog>
#include <QDir>
#include <QEvent>
#include <QFileInfo>
#include <QHeaderView>
#include <QScrollBar>
#include <QStorageInfo>
#include <QStandardItemModel>
#include <QJsonArray>
#include <QJsonObject>
#include <QMessageBox>
#include <QMenu>
#include <QMutex>
#include <QQueue>
#include <QSemaphore>
#include <QSet>
#include <QSortFilterProxyModel>
#include <QThread>
#include <QTimer>
#include <algorithm>
#include <utility>

namespace {
struct ScanBatches {
    QMutex mutex;
    QQueue<QList<ScanNodeUpdate>> pending;
    QSemaphore available{64};
};
}

class OtherItemsModel final : public QSortFilterProxyModel {
public:
    using QSortFilterProxyModel::QSortFilterProxyModel;
    void setDirectory(const QModelIndex &directory)
    {
#if QT_VERSION >= QT_VERSION_CHECK(6, 10, 0)
        beginFilterChange();
        directory_ = directory;
        endFilterChange(QSortFilterProxyModel::Direction::Rows);
#else
        directory_ = directory;
        invalidateRowsFilter();
#endif
    }

protected:
    bool filterAcceptsRow(int row, const QModelIndex &parent) const override
    {
        if (!directory_.isValid() || parent != directory_) return true;
        const auto item = sourceModel()->index(row, 0, parent);
        return !item.data(DiskRoles::Synthetic).toBool() &&
            isSmallSlice(item.data(DiskRoles::Size).toULongLong(), parent.data(DiskRoles::Size).toULongLong());
    }

private:
    QPersistentModelIndex directory_;
};

MainWindow::MainWindow(QWidget *parent) : QMainWindow(parent), ui_(std::make_unique<Ui::MainWindow>()), drivesModel_(new QStandardItemModel(this)), driveCardDelegate_(nullptr), favoriteProbe_(new FavoriteProbeController(this)), diskModel_(new DiskModel(this)), otherModel_(new OtherItemsModel(this)), queueModel_(new QueueModel(this)), duplicateCheck_(new DuplicateCheck(this))
{
    ui_->setupUi(this);
    const QIcon appIcon(QStringLiteral(":/images/app.png"));
    setWindowIcon(appIcon);
    ui_->appIcon->setPixmap(appIcon.pixmap(QSize(32, 32), devicePixelRatioF()));
    ui_->pathLabel->installEventFilter(this);
    ui_->workspaceSplitter->setStretchFactor(0, 1);
    ui_->workspaceSplitter->setStretchFactor(1, 0);
    connect(ui_->errorNotification, &QPushButton::toggled, this, [this](bool open) {
        ui_->errorPanel->setVisible(open);
        if (open) {
            const int height = ui_->workspaceSplitter->height();
            ui_->workspaceSplitter->setSizes({height * 3 / 4, height / 4});
            ui_->errorLog->setFocus(Qt::OtherFocusReason);
        }
    });
    connect(ui_->closeErrorPanel, &QPushButton::clicked, this, [this] {
        ui_->errorNotification->setChecked(false);
        ui_->errorNotification->setFocus(Qt::OtherFocusReason);
    });
    ui_->splitter->setStretchFactor(0, 1);
    setContentsModel(diskModel_);
    ui_->contentsView->setItemDelegate(new ContentsDelegate(ui_->contentsView));
    ui_->queueView->setModel(queueModel_);
    auto *queueDelegate = new QueueDelegate(ui_->queueView);
    ui_->queueView->setItemDelegate(queueDelegate);
    ui_->queueView->addActions({ui_->revealQueueAction, ui_->removeQueueAction});
    queueModel_->setProtectedConfirmation([this](const QString &path) {
        return QMessageBox::warning(this, tr("Protected location"),
            tr("%1 appears to be a system or application location. Add it to the queue?").arg(path),
            QMessageBox::Yes | QMessageBox::No, QMessageBox::No) == QMessageBox::Yes;
    });
    ui_->chart->setModel(diskModel_);
    ui_->drivesView->setModel(drivesModel_);
    driveCardDelegate_ = new DriveCardDelegate(ui_->drivesView->viewport());
    ui_->drivesView->setItemDelegate(driveCardDelegate_);
    connect(favoriteProbe_, &FavoriteProbeController::checked, this, [this](const QString &path, bool online, qint64 total, qint64 available) {
        for (int row = 0; row < drivesModel_->rowCount(); ++row) {
            auto *item = drivesModel_->item(row);
            if (!item->data(DriveRoles::Favorite).toBool() || item->data(DriveRoles::Path).toString() != path) continue;
            item->setData(online ? DriveRoles::Online : DriveRoles::Offline, DriveRoles::Status);
            item->setData(total, DriveRoles::Total);
            item->setData(available, DriveRoles::Available);
            item->setToolTip(online ? path : tr("%1\nOffline").arg(path));
        }
    });
    refreshDrives();
    resizeDriveGrid();
    connect(ui_->drivesView, &QListView::clicked, this, [this](const QModelIndex &index) {
        const QString path = index.data(DriveRoles::Path).toString();
        if (path.isEmpty() || worker_) return;
        if (index.data(DriveRoles::Favorite).toBool() && index.data(DriveRoles::Status).toInt() == DriveRoles::Offline) return;
        const auto cached = diskModel_->indexForPath(path);
        if (scannedTree_ && cached.isValid() && !cached.parent().isValid() &&
            !scannedTree_->root->identity.isEmpty() && captureIdentity(path) == scannedTree_->root->identity) {
            showDirectory(cached);
            ui_->statusLabel->setText(completedScanStatus_);
            ui_->statusLabel->show();
            return;
        }
        startScan(path);
    });
    ui_->drivesView->installEventFilter(this);
    connect(drivesModel_, &QAbstractItemModel::rowsInserted, this, &MainWindow::resizeDriveGrid);
    connect(drivesModel_, &QAbstractItemModel::rowsRemoved, this, &MainWindow::resizeDriveGrid);
    connect(drivesModel_, &QAbstractItemModel::modelReset, this, &MainWindow::resizeDriveGrid);
    ui_->drivesView->setContextMenuPolicy(Qt::CustomContextMenu);
    connect(ui_->drivesView, &QListView::customContextMenuRequested, this, [this](const QPoint &position) {
        const auto index = ui_->drivesView->indexAt(position);
        if (!index.data(DriveRoles::Favorite).toBool()) return;
        const QString path = index.data(DriveRoles::Path).toString();
        QMenu menu(this);
        Ui::FavoriteMenu menuUi;
        menuUi.setupUi(&menu);
        if (menu.exec(ui_->drivesView->viewport()->mapToGlobal(position)) != menuUi.removeAction) return;
        QString error;
        if (!settings_.removeFavorite(path, error)) {
            QMessageBox::warning(this, tr("Could not remove favorite"), error);
            return;
        }
        refreshDrives();
    });
    connect(ui_->addFavoriteButton, &QPushButton::clicked, this, [this] {
        FavoriteDialog dialog(this);
        if (dialog.exec() != QDialog::Accepted) return;
        QString error;
        if (!settings_.addFavorite(dialog.name(), dialog.path(), error)) {
            QMessageBox::warning(this, tr("Could not save favorite"), error);
            return;
        }
        refreshDrives();
    });
    connect(ui_->settingsButton, &QPushButton::clicked, this, [this] {
        QJsonObject settings;
        QString error;
        if (!settings_.read(settings, error)) {
            QMessageBox::warning(this, tr("Could not read settings"), error);
            return;
        }
        SettingsDialog dialog(settings.value(QStringLiteral("update_path")).toString(), this, autoCheckDuplicates_);
        if (dialog.exec() == QDialog::Accepted) {
            if (!settings_.setValues({{QStringLiteral("update_path"), dialog.updatePath()},
                                      {QStringLiteral("auto_check_duplicates"), dialog.autoCheckDuplicates()}}, error))
                QMessageBox::warning(this, tr("Could not save settings"), error);
            else {
                autoCheckDuplicates_ = dialog.autoCheckDuplicates();
                checkForUpdates();
            }
        }
    });
    connect(ui_->scanButton, &QPushButton::clicked, this, &MainWindow::chooseFolder);
    connect(ui_->cancelButton, &QPushButton::clicked, this, [this] {
        if (!worker_ || !cancelled_) return;
        cancelled_->store(true);
        ui_->cancelButton->setEnabled(false);
        ui_->statusLabel->setText(tr("Cancelling…"));
    });
    connect(ui_->homeButton, &QPushButton::clicked, this, [this] {
        if (worker_ && cancelled_) {
            cancelled_->store(true);
            ui_->cancelButton->setEnabled(false);
            ui_->cancelButton->hide();
            ui_->scanButton->show();
            ui_->statusLabel->setText(tr("Cancelling…"));
        }
        ui_->pages->setCurrentWidget(ui_->homePage);
        ui_->navigationFrame->hide();
        ui_->pathLabel->setText(tr("Select a folder to analyze"));
        ui_->contentsTitle->setText(tr("Contents"));
        ui_->contentsSize->setText(formatSize(0));
        ui_->contentsView->setRootIndex({});
        setContentsModel(diskModel_);
        otherModel_->setSourceModel(nullptr);
        otherParent_ = QModelIndex();
        showingOther_ = false;
        ui_->contentsView->hide();
        ui_->contentsActionPanel->hide();
        ui_->revealContentsButton->setEnabled(false);
        ui_->queueContentsButton->setEnabled(false);
        ui_->upButton->setEnabled(false);
        refreshDrives();
        checkForUpdates();
    });
    connect(ui_->upButton, &QPushButton::clicked, this, [this] {
        if (showingOther_) {
            otherParent_ = QModelIndex();
            showDirectory(current_);
        } else if (current_.parent().isValid()) {
            if (current_.parent() == otherParent_) showOther(otherParent_);
            else showDirectory(current_.parent());
        }
    });
    ui_->contentsView->setContextMenuPolicy(Qt::CustomContextMenu);
    connect(ui_->contentsView, &QTreeView::customContextMenuRequested, this, [this](const QPoint &position) {
        const auto index = ui_->contentsView->indexAt(position).siblingAtColumn(0);
        if (!index.isValid() || index.data(DiskRoles::Path).toString().isEmpty()) return;
        ui_->contentsView->setCurrentIndex(index);
        QMenu menu(this);
        Ui::ContentsMenu menuUi;
        menuUi.setupUi(&menu);
        menuUi.queueAction->setEnabled(!worker_);
        const auto selected = menu.exec(ui_->contentsView->viewport()->mapToGlobal(position));
        if (selected == menuUi.queueAction) queueModel_->addPath(index.data(DiskRoles::Path).toString());
        else if (selected == menuUi.revealAction) {
            QString error;
            if (!revealPath(index.data(DiskRoles::Path).toString(), error)) QMessageBox::warning(this, tr("Could not reveal item"), error);
        }
    });
    connect(ui_->contentsView, &QTreeView::clicked, this, [this](const QModelIndex &index) { auto node = index.siblingAtColumn(0); if (node.data(DiskRoles::Directory).toBool()) showDirectory(node); });
    connect(ui_->chart, &SunburstView::directoryActivated, this, &MainWindow::showDirectory);
    connect(ui_->chart, &SunburstView::otherActivated, this, &MainWindow::showOther);
    connect(ui_->queueView->selectionModel(), &QItemSelectionModel::currentChanged, this, [this] { updateQueueButtons(); });
    connect(ui_->queueContentsButton, &QPushButton::clicked, this, [this] {
        const auto item = ui_->contentsView->currentIndex().siblingAtColumn(0);
        if (item.isValid() && !item.data(DiskRoles::Synthetic).toBool())
            queueModel_->addPath(item.data(DiskRoles::Path).toString());
    });
    connect(ui_->revealContentsButton, &QPushButton::clicked, this, [this] {
        const auto index = ui_->contentsView->currentIndex().siblingAtColumn(0);
        QString error;
        if (!revealPath(index.data(DiskRoles::Path).toString(), error)) QMessageBox::warning(this, tr("Could not reveal item"), error);
    });
    const auto revealQueued = [this](const QModelIndex &index) {
        if (worker_ || !index.isValid()) return;
        QString error;
        if (!revealPath(index.data(QueueRoles::Path).toString(), error))
            QMessageBox::warning(this, tr("Could not reveal item"), error);
    };
    const auto removeQueued = [this](const QModelIndex &index) {
        if (!worker_ && index.isValid()) queueModel_->removeRow(index.row());
    };
    connect(queueDelegate, &QueueDelegate::revealRequested, this, revealQueued);
    connect(queueDelegate, &QueueDelegate::removeRequested, this, removeQueued);
    connect(ui_->revealQueueAction, &QAction::triggered, this, [this, revealQueued] {
        revealQueued(ui_->queueView->currentIndex());
    });
    connect(ui_->removeQueueAction, &QAction::triggered, this, [this, removeQueued] {
        removeQueued(ui_->queueView->currentIndex());
    });
    connect(ui_->trashButton, &QPushButton::clicked, this, [this] { executeCleanup(false); });
    connect(ui_->deleteButton, &QPushButton::clicked, this, [this] { executeCleanup(true); });
    auto updateQueue = [this] {
        ui_->queueTitle->setText(tr("QUEUE (%1)").arg(queueModel_->rowCount()));
        ui_->queueSize->setText(formatSize(queueModel_->totalSize()));
        updateQueueButtons();
    };
    connect(queueModel_, &QAbstractItemModel::rowsInserted, this, updateQueue);
    connect(queueModel_, &QAbstractItemModel::rowsRemoved, this, updateQueue);
    connect(queueModel_, &QAbstractItemModel::modelReset, this, updateQueue);
    connect(queueModel_, &QAbstractItemModel::dataChanged, this, updateQueue);
    connect(ui_->fileTypesButton, &QPushButton::clicked, this, [this] {
        FileTypesDialog dialog(categories_, this);
        dialog.exec();
    });
    connect(ui_->duplicatesButton, &QPushButton::clicked, this, [this] {
        if (!scannedTree_ || worker_) return;
        DuplicateFilesDialog dialog(scannedTree_->root, queueModel_, this, duplicateCheck_);
        connect(&dialog, &DuplicateFilesDialog::errorsReported, this, &MainWindow::reportErrors);
        dialog.exec();
    });
    connect(duplicateCheck_, &DuplicateCheck::started, this, [this] {
        updateDuplicateCheckControls();
        ui_->statusLabel->setText(tr("Checking duplicates…"));
    });
    connect(duplicateCheck_, &DuplicateCheck::progress, this, [this](int count, int total, bool prefix) {
        ui_->statusLabel->setText(prefix ? tr("Checking duplicate candidates… %1 / %2").arg(count).arg(total)
                                        : tr("Verifying duplicate files… %1 / %2").arg(count).arg(total));
    });
    connect(duplicateCheck_, &DuplicateCheck::finished, this, [this] {
        updateDuplicateCheckControls();
        if (!nextScanPath_.isEmpty()) {
            startScan(std::exchange(nextScanPath_, {}));
            return;
        }
        if (const auto *result = duplicateCheck_->result()) {
            reportErrors(result->errors);
            ui_->statusLabel->setText(tr("%1 · %2 duplicate groups").arg(completedScanStatus_).arg(result->groups.size()));
        } else {
            ui_->statusLabel->setText(completedScanStatus_ + tr(" · Duplicate check cancelled"));
        }
    });
    connect(ui_->cancelDuplicateCheck, &QPushButton::clicked, this, &MainWindow::cancelDuplicateCheck);
    connect(ui_->emptyDirsButton, &QPushButton::clicked, this, [this] {
        if (!scannedTree_ || worker_ || duplicateCheck_->isRunning()) return;
        const QString rootPath = scannedTree_->root->path;
        QStringList errors;
        EmptyDirectoriesDialog dialog(rootPath, queueModel_, this, &scannedTree_->emptyFolders);
        connect(&dialog, &EmptyDirectoriesDialog::errorsReported, &dialog, [&errors](const QStringList &reported) {
            errors.append(reported);
        });
        dialog.exec();
        applyRemovedPaths(dialog.removedPaths());
        reportErrors(errors);
    });
    connect(ui_->installUpdate, &QPushButton::clicked, this, &MainWindow::installUpdate);
    connect(ui_->themeButton, &QPushButton::clicked, this, [this] {
        const bool dark = !dark_;
        QString error;
        if (!settings_.setValue(QStringLiteral("qt_theme"), dark ? QStringLiteral("dark") : QStringLiteral("light"), error)) {
            QMessageBox::warning(this, tr("Could not save theme"), error);
            return;
        }
        setDark(dark);
    });
    QJsonObject settings;
    QString error;
    if (settings_.read(settings, error)) {
        autoCheckDuplicates_ = settings.value(QStringLiteral("auto_check_duplicates")).toBool();
        setDark(settings.contains(QStringLiteral("qt_theme"))
                    ? settings.value(QStringLiteral("qt_theme")).toString() != QStringLiteral("light")
                    : QApplication::styleHints()->colorScheme() != Qt::ColorScheme::Light);
    } else {
        setDark(true);
        ui_->statusLabel->show();
        ui_->statusLabel->setText(tr("Could not read settings"));
        reportErrors({error});
    }
    checkForUpdates();
}
MainWindow::~MainWindow()
{
    if (worker_) { cancelled_->store(true); worker_->wait(); delete worker_; }
}
void MainWindow::checkForUpdates()
{
    ++updateGeneration_;
    QJsonObject settings;
    QString error;
    if (!settings_.read(settings, error)) return;
    updatePath_ = settings.value(QStringLiteral("update_path")).toString().trimmed();
    ui_->updateBanner->hide();
    availableUpdate_ = {};
    if (updatePath_.isEmpty() || updateCheckActive_) return;
    const quint64 generation = updateGeneration_;
    updateCheckActive_ = true;
    auto *thread = new QThread;
    auto *worker = new UpdateCheckWorker(updatePath_, applicationVersion());
    worker->moveToThread(thread);
    connect(thread, &QThread::started, worker, &UpdateCheckWorker::run);
    connect(worker, &UpdateCheckWorker::finished, this, [this, generation](const UpdateCheckResult &result) {
        if (generation != updateGeneration_ || !result.error.isEmpty() || !result.available) return;
        availableUpdate_ = result;
        const bool installable = result.updateType == QStringLiteral("installer") && result.target == QStringLiteral("qt") && !result.file.isEmpty();
        ui_->updateBannerText->setText(installable
            ? tr("Update available — version %1").arg(result.latestVersion)
            : tr("Version %1 is available. This update package requires manual installation.").arg(result.latestVersion));
        ui_->installUpdate->setEnabled(installable);
        ui_->installUpdate->setToolTip(installable ? QString() : tr("This update package type is not yet supported."));
        ui_->updateBanner->show();
    });
    connect(worker, &UpdateCheckWorker::finished, thread, &QThread::quit, Qt::DirectConnection);
    connect(thread, &QThread::finished, worker, &QObject::deleteLater);
    connect(thread, &QThread::finished, this, [this, generation] {
        updateCheckActive_ = false;
        if (generation != updateGeneration_ && !updatePath_.isEmpty()) checkForUpdates();
    });
    connect(thread, &QThread::finished, thread, &QObject::deleteLater);
    thread->start();
}
void MainWindow::installUpdate()
{
    if (!availableUpdate_.available || availableUpdate_.updateType != QStringLiteral("installer") || availableUpdate_.target != QStringLiteral("qt")) return;
    const QString question = tr("Run the installer for version %1? File Destroyer will close so the update can be installed.")
                                 .arg(availableUpdate_.latestVersion);
    if (QMessageBox::question(this, tr("Install update"), question, QMessageBox::Yes | QMessageBox::No, QMessageBox::No) != QMessageBox::Yes) return;
    const QString folder = updatePath_;
    UpdateProgressDialog dialog(folder, availableUpdate_, this);
    if (dialog.exec() != QDialog::Accepted) return;
    QString error;
    if (!launchInstaller(dialog.stagedPath(), folder, error)) {
        QDir(QFileInfo(dialog.stagedPath()).absolutePath()).removeRecursively();
        QMessageBox::warning(this, tr("Could not start update"), error);
        return;
    }
    QApplication::quit();
}
void MainWindow::refreshDrives()
{
    favoriteProbe_->refresh({});
    drivesModel_->clear();
    QMap<QString, QStorageInfo> drives;
    auto volumes = QStorageInfo::mountedVolumes();
#ifdef Q_OS_LINUX
    // Prefer the top-level mount over nested mounts of the same device.
    std::sort(volumes.begin(), volumes.end(), [](const QStorageInfo &a, const QStorageInfo &b) {
        return a.rootPath().size() == b.rootPath().size() ? a.rootPath() < b.rootPath()
                                                        : a.rootPath().size() < b.rootPath().size();
    });
    QSet<QByteArray> listedDevices;
#endif
    for (const auto &volume : volumes) {
        if (!volume.isValid() || !volume.isReady()) continue;
#ifdef Q_OS_LINUX
        const auto path = volume.rootPath();
        const auto device = volume.device();
        if (path != QStringLiteral("/") &&
            (!device.startsWith("/dev/") || listedDevices.contains(device) ||
             path == QStringLiteral("/boot") || path.startsWith(QStringLiteral("/boot/")))) continue;
        listedDevices.insert(device);
#elif defined(Q_OS_MACOS)
        if (volume.rootPath() != QStringLiteral("/") && !volume.rootPath().startsWith(QStringLiteral("/Volumes/"))) continue;
#endif
        drives.insert(volume.rootPath(), volume);
    }
    for (auto it = drives.cbegin(); it != drives.cend(); ++it) {
        const auto &volume = it.value();
        QString name = volume.displayName().isEmpty() ? it.key() : volume.displayName();
#ifdef Q_OS_LINUX
        if (it.key() == QStringLiteral("/")) name = tr("Root File System");
        else if (name == it.key()) name = QFileInfo(it.key()).fileName();
#endif
        auto *item = new QStandardItem(name);
        item->setData(it.key(), DriveRoles::Path);
        item->setData(volume.bytesTotal(), DriveRoles::Total);
        item->setData(volume.bytesAvailable(), DriveRoles::Available);
        item->setToolTip(it.key());
        item->setEditable(false);
        drivesModel_->appendRow(item);
    }
    QJsonObject settings;
    QString error;
    if (!settings_.read(settings, error)) {
        ui_->statusLabel->show();
        ui_->statusLabel->setText(tr("Could not read settings"));
        reportErrors({error});
        return;
    }
    QStringList favoritePaths;
    for (const auto &value : settings.value(QStringLiteral("favorites")).toArray()) {
        const QJsonObject favorite = value.toObject();
        const QString path = favorite.value(QStringLiteral("path")).toString();
        if (path.isEmpty()) continue;
        favoritePaths.append(path);
        const QString name = favorite.value(QStringLiteral("name")).toString(path);
        auto *item = new QStandardItem(name);
        item->setData(path, Qt::UserRole);
        item->setData(true, DriveRoles::Favorite);
        item->setData(DriveRoles::Checking, DriveRoles::Status);
        item->setToolTip(path);
        item->setEditable(false);
        drivesModel_->appendRow(item);
    }
    favoriteProbe_->refresh(favoritePaths);
}
void MainWindow::chooseFolder()
{
    const QString path = QFileDialog::getExistingDirectory(this, tr("Choose a folder to analyze"));
    if (!path.isEmpty()) startScan(path);
}
void MainWindow::startScan(const QString &path)
{
    if (worker_) return;
    if (duplicateCheck_->isRunning()) {
        nextScanPath_ = path;
        cancelDuplicateCheck();
        return;
    }
    const auto previousTree = scannedTree_;
    reportedErrorCount_ = 0;
    ui_->errorNotification->setChecked(false);
    ui_->errorNotification->hide();
    ui_->errorLog->clear();
    cancelled_ = std::make_shared<std::atomic_bool>(false);
    auto token = cancelled_;
    ui_->scanButton->setVisible(false); ui_->cancelButton->setVisible(true);
    ui_->scanButton->setEnabled(false); ui_->drivesView->setEnabled(false); ui_->cancelButton->setEnabled(true);
    ui_->duplicatesButton->setEnabled(false); ui_->fileTypesButton->setEnabled(false); ui_->emptyDirsButton->setEnabled(false);
    ui_->statusLabel->show();
    ui_->statusLabel->setText(tr("Scanning %1…").arg(path));
    diskModel_->beginScan(path);
    showDirectory(diskModel_->index(0, 0));
    const auto batches = std::make_shared<ScanBatches>();
    auto *batchTimer = new QTimer(this);
    connect(batchTimer, &QTimer::timeout, this, [this, batches, token] {
        if (token->load()) return;
        QList<ScanNodeUpdate> batch;
        {
            const QMutexLocker lock(&batches->mutex);
            while (!batches->pending.isEmpty() && batch.size() < 1024) {
                batch.append(batches->pending.dequeue());
                batches->available.release();
            }
        }
        if (batch.isEmpty()) return;
        diskModel_->appendScanBatch(batch);
        if (current_.isValid()) {
            if (showingOther_) {
                otherModel_->setDirectory(current_);
                ui_->contentsSize->setText(formatSize(smallSliceTotal(current_)));
            } else {
                ui_->contentsSize->setText(formatSize(current_.data(DiskRoles::Size).toULongLong()));
            }
        }
        ui_->chart->scheduleRefresh();
    });
    batchTimer->start(25);
    worker_ = QThread::create([this, token, path, batches, batchTimer] {
        const auto result = scanDirectory(path, *token, [this, token](quint64 count) {
            QMetaObject::invokeMethod(this, [this, token, count] {
                if (token->load()) return;
                ui_->statusLabel->setText(tr("Scanning… %1 entries").arg(count));
            }, Qt::QueuedConnection);
        }, [batches, token](const QList<ScanNodeUpdate> &batch) {
            while (!token->load() && !batches->available.tryAcquire(1, 25)) {}
            if (token->load()) return;
            const QMutexLocker lock(&batches->mutex);
            batches->pending.enqueue(batch);
        });
        // Build the final model index on the worker while the live preview stays interactive.
        const auto tree = token->load() ? nullptr : indexDiskTree(result.root, result.entriesScanned);
        {
            QQueue<QList<ScanNodeUpdate>> undisplayed;
            const QMutexLocker lock(&batches->mutex);
            undisplayed.swap(batches->pending);
        }
        QMetaObject::invokeMethod(this, [this, token, tree, categories = result.categories, errors = result.errors,
                                         entries = result.entriesScanned, batchTimer] {
            batchTimer->stop();
            if (token->load()) {
                const bool onHome = ui_->pages->currentWidget() == ui_->homePage;
                diskModel_->setSnapshot(scannedTree_);
                if (!onHome && scannedTree_) showDirectory(diskModel_->index(0, 0));
                else if (!scannedTree_) {
                    ui_->pages->setCurrentWidget(ui_->homePage);
                    ui_->navigationFrame->hide();
                    ui_->contentsView->hide();
                    ui_->contentsActionPanel->hide();
                    ui_->contentsTitle->setText(tr("Contents"));
                    ui_->contentsSize->setText(formatSize(0));
                    ui_->pathLabel->setText(tr("Select a folder to analyze"));
                    ui_->upButton->setEnabled(false);
                }
                ui_->statusLabel->setText(tr("Scan cancelled"));
                return;
            }
            if (tree) {
                const QString viewedPath = current_.data(DiskRoles::Path).toString();
                const bool viewedOther = showingOther_;
                queueModel_->clear();
                queueModel_->setScanSnapshot(tree);
                diskModel_->setSnapshot(tree);
                categories_ = categories;
                scannedTree_ = tree;
                duplicateCheck_->clear();
                completedScanStatus_ = tr("Scan complete · %1 entries").arg(entries);
                ui_->duplicatesButton->setEnabled(true);
                ui_->emptyDirsButton->setEnabled(true);
                ui_->fileTypesButton->setEnabled(true);
                const auto restored = diskModel_->indexForPath(viewedPath);
                if (viewedOther && restored.isValid() && smallSliceTotal(restored)) showOther(restored);
                else showDirectory(restored.isValid() ? restored : diskModel_->index(0, 0));
            } else {
                diskModel_->setSnapshot(scannedTree_);
                if (scannedTree_) showDirectory(diskModel_->index(0, 0));
                else {
                    ui_->pages->setCurrentWidget(ui_->homePage);
                    ui_->navigationFrame->hide();
                    ui_->contentsView->hide();
                    ui_->contentsActionPanel->hide();
                    ui_->contentsTitle->setText(tr("Contents"));
                    ui_->contentsSize->setText(formatSize(0));
                    ui_->pathLabel->setText(tr("Select a folder to analyze"));
                    ui_->upButton->setEnabled(false);
                }
            }
            ui_->statusLabel->setText(tree ? completedScanStatus_ : tr("Scan failed"));
            reportErrors(errors);
        }, Qt::QueuedConnection);
    });
    connect(worker_, &QThread::finished, this, [this, batchTimer, previousTree] {
        batchTimer->deleteLater();
        worker_->deleteLater(); worker_ = nullptr;
        ui_->scanButton->setVisible(true); ui_->cancelButton->setVisible(false);
        ui_->scanButton->setEnabled(true); ui_->drivesView->setEnabled(true); ui_->cancelButton->setEnabled(false);
        ui_->duplicatesButton->setEnabled(bool(scannedTree_)); ui_->fileTypesButton->setEnabled(bool(scannedTree_)); ui_->emptyDirsButton->setEnabled(bool(scannedTree_));
        updateQueueButtons();
        if (autoCheckDuplicates_ && scannedTree_ && scannedTree_ != previousTree)
            duplicateCheck_->start(scannedTree_->root);
    });
    updateQueueButtons();
    worker_->start();
}
void MainWindow::updateQueueButtons()
{
    const bool enabled = !worker_ && !duplicateCheck_->isRunning() && queueModel_->rowCount() > 0;
    ui_->trashButton->setEnabled(enabled);
    ui_->deleteButton->setEnabled(enabled);
    const bool selected = ui_->queueView->currentIndex().isValid();
    ui_->removeQueueAction->setEnabled(!worker_ && selected);
    ui_->queueView->setEnabled(!worker_);
    const auto item = ui_->contentsView->currentIndex().siblingAtColumn(0);
    ui_->queueContentsButton->setEnabled(!worker_ && ui_->contentsView->isVisible() && item.isValid() && !item.data(DiskRoles::Path).toString().isEmpty());
    ui_->revealQueueAction->setEnabled(!worker_ && selected);
}
void MainWindow::updateDuplicateCheckControls()
{
    const bool running = duplicateCheck_->isRunning();
    ui_->cancelDuplicateCheck->setVisible(running);
    ui_->cancelDuplicateCheck->setEnabled(running);
    ui_->emptyDirsButton->setEnabled(!worker_ && !running && bool(scannedTree_));
    updateQueueButtons();
}
void MainWindow::cancelDuplicateCheck()
{
    duplicateCheck_->cancel();
    ui_->cancelDuplicateCheck->setEnabled(false);
    ui_->statusLabel->setText(tr("Cancelling duplicate check…"));
}
void MainWindow::executeCleanup(bool permanent)
{
    if (worker_ || duplicateCheck_->isRunning() || queueModel_->rowCount() == 0) return;
    const QString question = permanent
        ? tr("Permanently delete %1 queued items? This bypasses the trash.").arg(queueModel_->rowCount())
        : tr("Move %1 queued items to the trash?").arg(queueModel_->rowCount());
    if (QMessageBox::question(this, tr("Confirm cleanup"), question, QMessageBox::Yes | QMessageBox::No, QMessageBox::No) != QMessageBox::Yes) return;
    QList<CleanupTarget> targets;
    for (int row = 0; row < queueModel_->rowCount(); ++row) {
        const auto index = queueModel_->index(row, 0);
        targets.append({index.data(QueueRoles::Path).toString(), index.data(QueueRoles::EmptyOnly).toBool(),
                        index.data(QueueRoles::Identity).toMap()});
    }
    auto outcomes = std::make_shared<QList<CleanupOutcome>>();
    cancelled_ = std::make_shared<std::atomic_bool>(false);
    ui_->centralwidget->setEnabled(false);
    ui_->statusLabel->show();
    ui_->statusLabel->setText(permanent ? tr("Deleting queued items…") : tr("Moving queued items to trash…"));
    worker_ = QThread::create([targets, permanent, outcomes] { *outcomes = cleanupTargets(targets, permanent); });
    connect(worker_, &QThread::finished, this, [this, outcomes, permanent] {
        worker_->deleteLater();
        worker_ = nullptr;
        ui_->centralwidget->setEnabled(true);
        QStringList errors;
        QStringList removed;
        for (const auto &outcome : *outcomes) {
            if (outcome.error.isEmpty()) {
                removed.append(outcome.path);
                queueModel_->removePath(outcome.path);
            }
            else errors.append(tr("%1: %2").arg(outcome.path, outcome.error));
        }
        applyRemovedPaths(removed);
        ui_->statusLabel->setText(removed.isEmpty() ? tr("Cleanup failed")
            : permanent ? tr("Deleted %1 queued items").arg(removed.size()) : tr("Moved %1 queued items to trash").arg(removed.size()));
        updateQueueButtons();
        reportErrors(errors);
    });
    updateQueueButtons();
    worker_->start();
}
void MainWindow::applyRemovedPaths(const QStringList &paths)
{
    if (!scannedTree_ || paths.isEmpty()) return;
    QList<QPersistentModelIndex> locations;
    for (QModelIndex location = current_; location.isValid(); location = location.parent())
        locations.append(location);
    if (!diskModel_->removePaths(paths, categories_)) {
        scannedTree_.reset();
        duplicateCheck_->clear();
        queueModel_->setScanSnapshot({});
        completedScanStatus_.clear();
        ui_->duplicatesButton->setEnabled(false);
        ui_->emptyDirsButton->setEnabled(false);
        ui_->fileTypesButton->setEnabled(false);
        ui_->homeButton->click();
        return;
    }
    duplicateCheck_->prune([this](const QString &path) { return scannedTree_->find(path) != nullptr; });
    queueModel_->refreshSizes();
    completedScanStatus_ = tr("Scan complete · %1 entries").arg(scannedTree_->pathCount());
    if (ui_->pages->currentWidget() == ui_->homePage) return;
    for (const auto &location : locations) {
        if (!location.isValid()) continue;
        if (showingOther_ && otherParent_ == location && smallSliceTotal(location)) showOther(location);
        else showDirectory(location);
        return;
    }
    showDirectory(diskModel_->index(0, 0));
}

void MainWindow::showDirectory(const QModelIndex &index)
{
    const auto sourceIndex = index.model() == otherModel_ ? otherModel_->mapToSource(index) : index;
    displayDirectory(sourceIndex, false);
}

void MainWindow::showOther(const QModelIndex &index)
{
    otherParent_ = index;
    displayDirectory(index, true);
}

void MainWindow::displayDirectory(const QModelIndex &index, bool other)
{
    if (!index.isValid()) return;
    current_ = index;
    showingOther_ = other;
    ui_->navigationFrame->show();
    ui_->contentsView->setVisible(true);
    if (other) {
        otherModel_->setDirectory(index);
        if (!otherModel_->sourceModel()) otherModel_->setSourceModel(diskModel_);
        setContentsModel(otherModel_);
        ui_->contentsView->setRootIndex(otherModel_->mapFromSource(index));
    } else {
        setContentsModel(diskModel_);
        otherModel_->setSourceModel(nullptr);
        ui_->contentsView->setRootIndex(index);
    }
    ui_->contentsView->selectionModel()->clear();
    ui_->contentsActionPanel->hide();
    ui_->chart->setRootIndex(index, other);
    updatePathLabel();
    ui_->contentsTitle->setText(other ? tr("Other") : index.data().toString());
    ui_->contentsSize->setText(formatSize(other ? smallSliceTotal(index) : index.data(DiskRoles::Size).toULongLong()));
    ui_->upButton->setEnabled(other || index.parent().isValid());
    ui_->pages->setCurrentWidget(ui_->analysisPage);
}

void MainWindow::setContentsModel(QAbstractItemModel *model)
{
    auto *view = ui_->contentsView;
    if (view->model() == model) return;
    auto *oldSelection = view->selectionModel();
    view->setModel(model);
    if (oldSelection && oldSelection->parent() == view) oldSelection->deleteLater();
    view->header()->setSectionResizeMode(0, QHeaderView::Stretch);
    view->header()->setStretchLastSection(false);
    view->header()->setSectionResizeMode(1, QHeaderView::Fixed);
    view->header()->resizeSection(1, 100);
    connect(view->selectionModel(), &QItemSelectionModel::currentChanged, this, [this](const QModelIndex &index) {
        const auto item = index.siblingAtColumn(0);
        const bool actionable = ui_->contentsView->isVisible() && item.isValid() && !item.data(DiskRoles::Path).toString().isEmpty();
        ui_->contentsActionPanel->setVisible(actionable);
        ui_->revealContentsButton->setEnabled(actionable);
        ui_->queueContentsButton->setEnabled(actionable && !worker_);
    });
}
bool MainWindow::eventFilter(QObject *object, QEvent *event)
{
    if (event->type() == QEvent::Resize) {
        if (object == ui_->drivesView) resizeDriveGrid();
        else if (object == ui_->pathLabel) updatePathLabel();
    }
    return QMainWindow::eventFilter(object, event);
}

void MainWindow::updatePathLabel()
{
    QString path = current_.data(DiskRoles::Path).toString();
    if (showingOther_) path = tr("%1 · Other").arg(path);
    const auto metrics = ui_->pathLabel->fontMetrics();
    const int controlsWidth = ui_->breadcrumb->minimumSizeHint().width();
    ui_->breadcrumb->setMaximumWidth(controlsWidth + metrics.horizontalAdvance(path));
    const QString elided = metrics.elidedText(
        path, Qt::ElideMiddle, ui_->pathLabel->contentsRect().width());
    ui_->pathLabel->setText(elided);
    ui_->pathLabel->setToolTip(elided == path ? QString() : path.toHtmlEscaped());
}

void MainWindow::reportErrors(const QStringList &errors)
{
    if (errors.isEmpty()) return;
    auto *scrollbar = ui_->errorLog->verticalScrollBar();
    const int previousPosition = scrollbar->value();
    const bool atBottom = previousPosition == scrollbar->maximum();
    ui_->errorLog->appendPlainText(errors.join(QLatin1Char('\n')));
    scrollbar->setValue(atBottom ? scrollbar->maximum() : previousPosition);
    reportedErrorCount_ += errors.size();
    ui_->errorNotification->setText(reportedErrorCount_ == 1
        ? tr("1 error · View log") : tr("%1 errors · View log").arg(reportedErrorCount_));
    ui_->errorNotification->show();
}

void MainWindow::resizeDriveGrid()
{
    auto *view = ui_->drivesView;
    constexpr int gap = 18;
    constexpr int rowHeight = 150;
    const int width = view->width();
    const int columns = qBound(1, width / 295, 3);
    const int rows = (drivesModel_->rowCount() + columns - 1) / columns;
    const bool scroll = rows > 3;
    const int scrollWidth = scroll ? view->style()->pixelMetric(QStyle::PM_ScrollBarExtent) : 0;
    const int cellWidth = qMax(gap + 1, (width - scrollWidth) / columns);
    view->setGridSize({cellWidth, rowHeight});
    view->setVerticalScrollBarPolicy(scroll ? Qt::ScrollBarAlwaysOn : Qt::ScrollBarAlwaysOff);
    view->setFixedHeight(qMin(rows, 3) * rowHeight);
}

void MainWindow::setDark(bool dark)
{
    dark_ = dark;
    ui_->themeButton->setIcon(QIcon(dark ? QStringLiteral(":/images/sun.png") : QStringLiteral(":/images/moon.png")));
    driveCardDelegate_->setDark(dark);
    static_cast<QueueDelegate *>(ui_->queueView->itemDelegate())->setDark(dark);
    ui_->queueView->viewport()->update();
    ui_->drivesView->viewport()->update();
    const QString bg = dark ? "#030712" : "#f9fafb";
    const QString panel = dark ? "#111827" : "#ffffff";
    const QString fg = dark ? "#f3f4f6" : "#1f2937";
    const QString border = dark ? "#374151" : "#e5e7eb";
    const QString surface = dark ? "#161e2b" : "#f8fafc";
    const QString muted = dark ? "#9ca9bc" : "#64748b";
    const QString action = dark ? "#93bbfa" : "#1d4ed8";
    const QString danger = dark ? "#3a1c26" : "#fee2e2";
    const QString dangerText = dark ? "#fca5a5" : "#b91c1c";
    setStyleSheet(QStringLiteral(
        "QWidget { color: %2; } QMainWindow, QWidget#workspace, QWidget#homePage, QWidget#analysisPage { background: %1; } "
        "QFrame#header { background: %3; border-bottom: 1px solid %4; } "
        "QSplitter::handle { background: %4; } QFrame#settingsDivider { color: %4; } "
        "QFrame#contentsPanel, QFrame#queuePanel { background: %5; } "
        "QFrame#contentsHeading, QFrame#queueHeading, QFrame#queueFooter { background: %3; } "
        "QFrame#queueHeading, QFrame#queueFooter { border-top: 1px solid %4; } QFrame#queueHeading { border-bottom: 1px solid %4; } "
        "QAbstractItemView { background: transparent; border: none; outline: none; alternate-background-color: %3; } "
        "QAbstractItemView::item:selected { background: #2563eb; color: white; } "
        "QListView#queueView QScrollBar:vertical { width: 8px; background: transparent; margin: 3px 0; } "
        "QListView#queueView QScrollBar::handle:vertical { background: %4; border-radius: 4px; min-height: 24px; } "
        "QListView#queueView QScrollBar::handle:vertical:hover { background: %6; } "
        "QListView#queueView QScrollBar::add-line:vertical, QListView#queueView QScrollBar::sub-line:vertical { height: 0px; } "
        "QListView#queueView QScrollBar::add-page:vertical, QListView#queueView QScrollBar::sub-page:vertical { background: transparent; } "
        "QFrame#updateBanner { background: #047857; border-radius: 8px; } QLabel#updateBannerText { color: white; font-weight: bold; } "
        "QPushButton { background: %5; border: 1px solid %4; border-radius: 7px; padding: 8px 15px; } "
        "QPushButton:hover { border-color: #3b82f6; } QPushButton:disabled { color: %6; } "
        "QPushButton#themeButton, QPushButton#settingsButton { border: 1px solid transparent; background: transparent; padding: 7px; } "
        "QPushButton#themeButton:hover, QPushButton#settingsButton:hover { background: %5; } "
        "QPushButton#addFavoriteButton { color: %7; padding: 12px 21px; border-radius: 11px; } "
        "QPushButton#scanButton { background: #2563eb; color: white; border-color: #2563eb; } "
        "QPushButton#cancelButton { background: #dc2626; color: white; border-color: #dc2626; } "
        "QPushButton#deleteButton { background: %8; color: %9; border-color: %8; } "
        "QPushButton#deleteButton:disabled { color: %6; } QPushButton#deleteButton:enabled:hover { background: #b91c1c; color: white; } QPushButton#trashButton:enabled:hover { background: #c2410c; color: white; } "
        "QFrame#header QLabel#titleLabel { color: #9295ef; font-size: 20px; font-weight: bold; } "
        "QLabel#welcomeLabel { font-size: 30px; font-weight: bold; } "
        "QLabel#contentsTitle { font-size: 18px; font-weight: bold; } "
        "QLabel#queueTitle { color: #f87171; font-weight: bold; } "
        "QLabel#contentsSize { color: %7; font-family: monospace; } QLabel#queueSize { color: %6; font-family: monospace; } "
        "QFrame#breadcrumb { background: %3; border: 1px solid %4; border-radius: 18px; } "
        "QFrame#breadcrumb QLabel#pathLabel { color: %6; font-family: monospace; } "
        "QPushButton#homeButton, QPushButton#upButton { background: transparent; border: 1px solid transparent; padding: 4px 7px; } "
        "QPushButton#upButton { color: %7; font-weight: 600; } QPushButton#upButton:disabled { color: %6; } "
        "QPushButton#homeButton:hover, QPushButton#upButton:enabled:hover { background: %5; border-color: %4; } "
        "QToolTip { background: %3; color: %2; border: 1px solid %4; padding: 7px 10px; } "
        "QLabel#sunburstTooltip { background: %3; color: %2; border: 1px solid %4; border-radius: 9px; padding: 9px 12px; } "
        "QFrame#errorPanel { background: %3; border-top: 1px solid %4; } "
        "QLabel#errorPanelTitle { font-weight: bold; } "
        "QPlainTextEdit#errorLog { background: %1; color: %2; font-family: monospace; border: 1px solid %4; padding: 6px; } "
        "QPushButton#errorNotification { color: %9; background: %8; padding: 4px 10px; } "
        "QPushButton#errorNotification:checked { border-color: %9; } "
        "QLabel#statusLabel { color: %6; padding: 3px 12px; }"
        R"(
        QDialog { background-color: %1; }
        QDialog QLabel[dialogRole="title"] { font-size: 23px; font-weight: bold; }
        QDialog QLabel[dialogRole="muted"], QDialog QLabel:disabled { color: %6; }
        QDialog QLabel[dialogRole="path"] { color: %7; font-family: monospace; }
        QDialog QFrame#dialogFooter { border-top: 1px solid %4; }
        QDialog QFrame#dialogSurface, QDialog QAbstractItemView {
            background-color: %3;
            alternate-background-color: %5;
            border: 1px solid %4;
            border-radius: 8px;
        }
        QDialog QAbstractItemView::item { padding: 6px 8px; }
        QDialog QHeaderView { background-color: %5; border: none; }
        QDialog QHeaderView::section {
            background-color: %5;
            color: %6;
            font-weight: bold;
            padding: 8px;
            border: none;
            border-bottom: 1px solid %4;
        }
        QDialog QLineEdit {
            background-color: %3;
            border: 1px solid %4;
            border-radius: 7px;
            padding: 8px 10px;
            selection-background-color: #2563eb;
            selection-color: white;
            placeholder-text-color: %6;
        }
        QDialog QLineEdit:focus, QDialog QPushButton:focus { border-color: #3b82f6; }
        QDialog QProgressBar {
            background-color: %5;
            border: 1px solid %4;
            border-radius: 5px;
            min-height: 8px;
            max-height: 8px;
        }
        QDialog QProgressBar::chunk { background-color: #3b82f6; border-radius: 4px; }
        QDialog QDialogButtonBox { dialogbuttonbox-buttons-have-icons: 0; }
        QDialog QDialogButtonBox[dialogRole="formButtons"] QPushButton:default:enabled,
        QDialog QPushButton[dialogAction="primary"]:enabled {
            background-color: #2563eb;
            color: white;
            border-color: #2563eb;
        }
        QDialog QDialogButtonBox[dialogRole="formButtons"] QPushButton:default:enabled:hover,
        QDialog QPushButton[dialogAction="primary"]:enabled:hover { background-color: #1d4ed8; }
        QDialog QDialogButtonBox[dialogRole="formButtons"] QPushButton:default:focus,
        QDialog QPushButton[dialogAction="primary"]:focus { border-color: %7; }
        QDialog QCheckBox::indicator, QDialog QAbstractItemView::indicator {
            width: 14px;
            height: 14px;
            background-color: %3;
            border: 1px solid %6;
            border-radius: 4px;
        }
        QDialog QCheckBox::indicator:disabled { border-color: %4; }
        QDialog QCheckBox::indicator:checked, QDialog QAbstractItemView::indicator:checked {
            image: url(:/images/check.png);
            border-color: transparent;
        }
        QDialog QCheckBox::indicator:indeterminate, QDialog QAbstractItemView::indicator:indeterminate {
            image: url(:/images/dash.png);
            border-color: transparent;
        }
        QDialog QPushButton[dialogAction="danger"]:enabled {
            background-color: %8;
            color: %9;
            border-color: %8;
        }
        QDialog QPushButton[dialogAction="danger"]:enabled:hover { background-color: #b91c1c; color: white; }
        QDialog QPushButton[dialogAction="danger"]:focus { border-color: %9; }
        QDialog QScrollBar:vertical { width: 9px; background: transparent; margin: 4px 1px; }
        QDialog QScrollBar::handle:vertical { background: %4; border-radius: 3px; min-height: 24px; }
        QDialog QScrollBar::handle:vertical:hover { background: %6; }
        QDialog QScrollBar::add-line:vertical, QDialog QScrollBar::sub-line:vertical { height: 0px; }
        QDialog QScrollBar::add-page:vertical, QDialog QScrollBar::sub-page:vertical { background: transparent; }
        )")
        .arg(bg, fg, panel, border, surface, muted, action, danger, dangerText));
}
