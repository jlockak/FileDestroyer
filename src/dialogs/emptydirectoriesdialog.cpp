#include "emptydirectoriesdialog.h"
#include "ui_EmptyDirectoriesDialog.h"
#include "models/queuemodel.h"
#include "platform/cleanup.h"
#include "platform/revealpath.h"
#include <QMessageBox>
#include <QElapsedTimer>
#include <QSignalBlocker>
#include <QSet>
#include <QStandardItemModel>
#include <QThread>

EmptyDirectoriesDialog::EmptyDirectoriesDialog(const QString &path, QueueModel *queue, QWidget *parent,
                                               QMap<QString, QVariantMap> *scannedEmptyFolders)
    : QDialog(parent), ui_(std::make_unique<Ui::EmptyDirectoriesDialog>()), queue_(queue),
      model_(new QStandardItemModel(this)), worker_(nullptr), path_(path), scannedEmptyFolders_(scannedEmptyFolders),
      cancelled_(std::make_shared<std::atomic_bool>(false))
{
    ui_->setupUi(this);
    ui_->rootLabel->setText(path);
    ui_->results->setModel(model_);
    connect(ui_->close, &QPushButton::clicked, this, &QDialog::reject);
    connect(ui_->cancel, &QPushButton::clicked, this, [this] {
        cancelled_->store(true);
        ui_->status->setText(tr("Cancelling…"));
    });
    connect(ui_->selectAll, &QCheckBox::clicked, this, [this](bool checked) {
        selectingAll_ = true;
        for (int row = 0; row < model_->rowCount(); ++row)
            model_->item(row)->setCheckState(checked ? Qt::Checked : Qt::Unchecked);
        selectingAll_ = false;
        updateSelection();
    });
    connect(model_, &QStandardItemModel::itemChanged, this, [this] { if (!selectingAll_) updateSelection(); });
    connect(ui_->queueSelected, &QPushButton::clicked, this, [this] {
        for (int row = 0; row < model_->rowCount(); ++row) {
            auto *item = model_->item(row);
            if (item->checkState() == Qt::Checked) queue_->addEmptyDirectory(item->data(Qt::UserRole).toString(), item->data(Qt::UserRole + 1).toMap());
        }
        accept();
    });
    connect(ui_->scanAgain, &QPushButton::clicked, this, &EmptyDirectoriesDialog::startScan);
    connect(ui_->deleteSelected, &QPushButton::clicked, this, &EmptyDirectoriesDialog::deleteSelected);
    connect(ui_->results->selectionModel(), &QItemSelectionModel::currentChanged, this, [this](const QModelIndex &index) {
        ui_->revealSelected->setEnabled(index.isValid());
    });
    connect(ui_->revealSelected, &QPushButton::clicked, this, [this] {
        QString error;
        if (!revealPath(ui_->results->currentIndex().data(Qt::UserRole).toString(), error))
            QMessageBox::warning(this, tr("Could not reveal folder"), error);
    });
    if (scannedEmptyFolders) {
        EmptyDirResult result;
        for (auto it = scannedEmptyFolders->cbegin(); it != scannedEmptyFolders->cend(); ++it) {
            result.paths.append(it.key());
            result.identities.insert(it.key(), it.value());
        }
        ui_->progress->hide();
        ui_->cancel->setEnabled(false);
        ui_->scanAgain->setEnabled(true);
        showResults(result);
    } else startScan();
}
EmptyDirectoriesDialog::~EmptyDirectoriesDialog()
{
    cancelled_->store(true);
    if (worker_) { worker_->wait(); delete worker_; }
}
void EmptyDirectoriesDialog::startScan()
{
    if (worker_) return;
    cancelled_ = std::make_shared<std::atomic_bool>(false);
    model_->clear();
    ui_->selectAll->setEnabled(false);
    ui_->scanAgain->setEnabled(false);
    ui_->queueSelected->setEnabled(false);
    ui_->deleteSelected->setEnabled(false);
    ui_->revealSelected->setEnabled(false);
    ui_->cancel->setEnabled(true);
    ui_->progress->show();
    ui_->status->setText(tr("Scanning folders…"));
    auto token = cancelled_;
    worker_ = QThread::create([this, token] {
        auto result = scanEmptyDirectories(path_, *token, [this](quint64 count) {
            QMetaObject::invokeMethod(this, [this, count] {
                ui_->status->setText(tr("Scanning folders… %1 checked").arg(count));
            }, Qt::QueuedConnection);
        });
        QMetaObject::invokeMethod(this, [this, token, result] {
            ui_->cancel->setEnabled(false);
            ui_->progress->hide();
            if (token->load()) ui_->status->setText(tr("Empty-folder scan cancelled"));
            else {
                if (scannedEmptyFolders_) {
                    scannedEmptyFolders_->clear();
                    for (const auto &path : result.paths)
                        scannedEmptyFolders_->insert(path, result.identities.value(path));
                }
                showResults(result);
            }
        }, Qt::QueuedConnection);
    });
    connect(worker_, &QThread::finished, this, [this] {
        worker_->deleteLater();
        worker_ = nullptr;
        ui_->scanAgain->setEnabled(true);
    });
    worker_->start();
}
void EmptyDirectoriesDialog::deleteSelected()
{
    if (worker_) return;
    QList<CleanupTarget> targets;
    for (int row = 0; row < model_->rowCount(); ++row) {
        auto *item = model_->item(row);
        if (item->checkState() == Qt::Checked)
            targets.append({item->data(Qt::UserRole).toString(), true, item->data(Qt::UserRole + 1).toMap()});
    }
    if (targets.isEmpty()) return;
    bool protectedLocation = false;
    for (const auto &target : targets) protectedLocation |= QueueModel::isProtectedPath(target.path);
    if (protectedLocation && QMessageBox::warning(this, tr("Protected location"),
        tr("The selection contains system or application folders. Continue?"),
        QMessageBox::Yes | QMessageBox::No, QMessageBox::No) != QMessageBox::Yes) return;
    if (QMessageBox::question(this, tr("Delete empty folders"),
        tr("Permanently delete %1 selected empty folders?").arg(targets.size()),
        QMessageBox::Yes | QMessageBox::No, QMessageBox::No) != QMessageBox::Yes) return;
    auto outcomes = std::make_shared<QList<CleanupOutcome>>();
    setEnabled(false);
    worker_ = QThread::create([targets, outcomes] { *outcomes = cleanupTargets(targets, true); });
    connect(worker_, &QThread::finished, this, [this, outcomes] {
        worker_->deleteLater();
        worker_ = nullptr;
        setEnabled(true);
        QStringList errors;
        QSet<QString> removed;
        for (const auto &outcome : *outcomes) {
            if (outcome.error.isEmpty()) {
                removed.insert(outcome.path);
                removedPaths_.append(outcome.path);
                if (scannedEmptyFolders_) scannedEmptyFolders_->remove(outcome.path);
                queue_->removePath(outcome.path);
            }
            else errors.append(tr("%1: %2").arg(outcome.path, outcome.error));
        }
        for (int row = model_->rowCount() - 1; row >= 0; --row)
            if (removed.contains(model_->item(row)->data(Qt::UserRole).toString())) model_->removeRow(row);
        ui_->selectAll->setEnabled(model_->rowCount() > 0);
        updateSelection();
        ui_->status->setText(errors.isEmpty() ? tr("%1 empty folders remaining").arg(model_->rowCount())
                                             : tr("%1 empty folders remaining · see Error Log").arg(model_->rowCount()));
        if (!errors.isEmpty()) emit errorsReported(errors);
    });
    worker_->start();
}
void EmptyDirectoriesDialog::showResults(const EmptyDirResult &result)
{
    for (const auto &path : result.paths) {
        auto *item = new QStandardItem(path);
        item->setData(path, Qt::UserRole);
        item->setData(result.identities.value(path), Qt::UserRole + 1);
        item->setToolTip(path);
        item->setCheckable(true);
        item->setCheckState(Qt::Unchecked);
        model_->appendRow(item);
    }
    QString status = result.paths.isEmpty() ? tr("No empty folders found")
        : tr("%1 empty folders found").arg(result.paths.size());
    if (result.errorCount) status += tr(" · %1 folders could not be checked (see Error Log)").arg(result.errorCount);
    ui_->status->setText(status);
    if (!result.errors.isEmpty()) emit errorsReported(result.errors);
    ui_->selectAll->setEnabled(!result.paths.isEmpty());
    updateSelection();
}
void EmptyDirectoriesDialog::updateSelection()
{
    int checked = 0;
    for (int row = 0; row < model_->rowCount(); ++row)
        if (model_->item(row)->checkState() == Qt::Checked) ++checked;
    ui_->queueSelected->setEnabled(checked > 0);
    ui_->deleteSelected->setEnabled(checked > 0);
    const QSignalBlocker blocker(ui_->selectAll);
    ui_->selectAll->setTristate(checked > 0 && checked < model_->rowCount());
    ui_->selectAll->setCheckState(checked == 0 ? Qt::Unchecked :
        checked == model_->rowCount() ? Qt::Checked : Qt::PartiallyChecked);
}
