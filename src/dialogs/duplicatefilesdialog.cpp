#include "duplicatefilesdialog.h"
#include "ui_DuplicateFilesDialog.h"
#include "models/diskmodel.h"
#include "models/queuemodel.h"
#include "platform/cleanup.h"
#include <QHeaderView>
#include <QStandardItemModel>

DuplicateFilesDialog::DuplicateFilesDialog(const std::shared_ptr<DiskNode> &root, QueueModel *queue, QWidget *parent, DuplicateCheck *check)
    : QDialog(parent), ui_(std::make_unique<Ui::DuplicateFilesDialog>()), queue_(queue),
      model_(new QStandardItemModel(this)), check_(check ? check : new DuplicateCheck(this))
{
    ui_->setupUi(this);
    model_->setHorizontalHeaderLabels({tr("File / Group"), tr("Size"), tr("Status")});
    ui_->results->setModel(model_);
    ui_->results->header()->setStretchLastSection(false);
    ui_->results->header()->setSectionResizeMode(0, QHeaderView::Stretch);
    ui_->results->header()->setSectionResizeMode(1, QHeaderView::ResizeToContents);
    ui_->results->header()->setSectionResizeMode(2, QHeaderView::ResizeToContents);
    connect(ui_->close, &QPushButton::clicked, this, &QDialog::reject);
    connect(ui_->cancel, &QPushButton::clicked, this, [this] {
        check_->cancel();
        ui_->cancel->setEnabled(false);
        ui_->status->setText(tr("Cancelling…"));
    });
    connect(ui_->queueAll, &QPushButton::clicked, this, &DuplicateFilesDialog::queueExtras);
    connect(ui_->queueSelected, &QPushButton::clicked, this, [this] {
        const auto index = ui_->results->currentIndex().siblingAtColumn(0);
        if (!index.isValid() || !index.parent().isValid()) return;
        int remaining = 0;
        const auto parent = index.parent();
        for (int row = 0; row < model_->rowCount(parent); ++row)
            if (!queue_->containsPath(model_->index(row, 0, parent).data(Qt::UserRole).toString())) ++remaining;
        const QString path = index.data(Qt::UserRole).toString();
        if (remaining > 1 && path != parent.data(Qt::UserRole + 1).toString() && !queue_->containsPath(path) &&
            isCurrent(keeper(model_->itemFromIndex(parent))) && isCurrent(model_->itemFromIndex(index)))
            queue_->addPath(path);
        updateQueueStates();
    });
    connect(ui_->unqueueSelected, &QPushButton::clicked, this, [this] {
        const auto index = ui_->results->currentIndex().siblingAtColumn(0);
        if (index.isValid() && index.parent().isValid()) queue_->removePath(index.data(Qt::UserRole).toString());
        updateQueueStates();
    });
    connect(ui_->keepSelected, &QPushButton::clicked, this, [this] {
        const auto index = ui_->results->currentIndex().siblingAtColumn(0);
        if (!index.isValid() || !index.parent().isValid()) return;
        auto *group = model_->itemFromIndex(index.parent());
        const QString oldKept = group->data(Qt::UserRole + 1).toString();
        const QString newKept = index.data(Qt::UserRole).toString();
        if (!isCurrent(model_->itemFromIndex(index))) return;
        auto *previousKeeper = keeper(group);
        bool hadQueued = false;
        for (int row = 0; row < group->rowCount(); ++row)
            hadQueued |= queue_->containsPath(group->child(row, 0)->data(Qt::UserRole).toString());
        queue_->removePath(newKept);
        group->setData(newKept, Qt::UserRole + 1);
        if (hadQueued && oldKept != newKept && isCurrent(previousKeeper)) queue_->addPath(oldKept);
        updateQueueStates();
    });
    connect(ui_->queueGroup, &QPushButton::clicked, this, [this] {
        auto index = ui_->results->currentIndex().siblingAtColumn(0);
        if (index.parent().isValid()) index = index.parent();
        if (index.isValid()) queueGroup(model_->itemFromIndex(index));
        updateQueueStates();
    });
    connect(ui_->results->selectionModel(), &QItemSelectionModel::currentChanged, this, [this] { updateQueueStates(); });
    const auto showChecking = [this] {
        model_->removeRows(0, model_->rowCount());
        ui_->queueAll->setEnabled(false);
        updateQueueStates();
        ui_->checkAgain->setEnabled(false);
        ui_->cancel->setEnabled(true);
        ui_->progress->setRange(0, 0);
        ui_->progress->show();
        ui_->status->setText(tr("Finding duplicates…"));
    };
    const auto showFinished = [this] {
        ui_->cancel->setEnabled(false);
        ui_->checkAgain->setEnabled(true);
        ui_->progress->hide();
        if (const auto *result = check_->result()) showResults(*result);
        else ui_->status->setText(tr("Duplicate search cancelled"));
    };
    connect(check_, &DuplicateCheck::started, this, showChecking);
    connect(check_, &DuplicateCheck::finished, this, showFinished);
    connect(check_, &DuplicateCheck::progress, this, [this](int count, int total, bool prefix) {
        ui_->progress->setRange(0, total);
        ui_->progress->setValue(count);
        ui_->status->setText(prefix ? tr("Checking file prefixes… %1 / %2").arg(count).arg(total)
                                    : tr("Verifying complete files… %1 / %2").arg(count).arg(total));
    });
    connect(ui_->checkAgain, &QPushButton::clicked, this, [this, root] { check_->start(root); });
    if (check_->isRunning()) showChecking();
    else if (check_->result()) showFinished();
    else check_->start(root);
}

DuplicateFilesDialog::~DuplicateFilesDialog() = default;

void DuplicateFilesDialog::showResults(const DuplicateResult &result)
{
    quint64 savings = 0;
    for (const auto &group : result.groups) {
        auto *name = new QStandardItem(tr("%1 copies").arg(group.files.size()));
        auto *size = new QStandardItem(tr("%1 each").arg(formatSize(group.logicalSize)));
        name->setData(group.files.first().path, Qt::UserRole + 1);
        model_->appendRow({name, size, new QStandardItem});
        for (const auto &file : group.files) {
            auto *path = new QStandardItem(file.path);
            path->setData(file.path, Qt::UserRole);
            path->setData(file.identity, Qt::UserRole + 2);
            path->setToolTip(file.path);
            name->appendRow({path, new QStandardItem(formatSize(file.allocatedSize)), new QStandardItem});
            savings += file.allocatedSize;
        }
        quint64 smallest = group.files.first().allocatedSize;
        for (const auto &file : group.files) smallest = qMin(smallest, file.allocatedSize);
        savings -= smallest;
    }
    QString status = result.groups.isEmpty() ? tr("No duplicates found")
        : tr("%1 duplicate groups · up to %2 in extra copies").arg(result.groups.size()).arg(formatSize(savings));
    if (result.errorCount) status += tr(" · %1 files could not be checked (see Error Log)").arg(result.errorCount);
    ui_->status->setText(status);
    ui_->results->expandAll();
    ui_->queueAll->setEnabled(!result.groups.isEmpty());
    updateQueueStates();
}
void DuplicateFilesDialog::updateQueueStates()
{
    for (int group = 0; group < model_->rowCount(); ++group) {
        auto *parent = model_->item(group, 0);
        for (int row = 0; row < parent->rowCount(); ++row) {
            const auto path = parent->child(row, 0)->data(Qt::UserRole).toString();
            const QString state = queue_->containsPath(path) ? tr("Queued") :
                path == parent->data(Qt::UserRole + 1).toString() ? tr("Kept") : tr("Available");
            parent->child(row, 2)->setText(state);
        }
    }
    const auto selected = ui_->results->currentIndex().siblingAtColumn(0);
    const bool fileSelected = selected.isValid() && selected.parent().isValid();
    const QString selectedPath = selected.data(Qt::UserRole).toString();
    const bool queued = fileSelected && queue_->containsPath(selectedPath);
    const QString kept = fileSelected ? selected.parent().data(Qt::UserRole + 1).toString() : QString();
    ui_->queueSelected->setEnabled(fileSelected && !queued && selectedPath != kept);
    ui_->unqueueSelected->setEnabled(queued);
    ui_->keepSelected->setEnabled(fileSelected && selectedPath != kept);
    ui_->queueGroup->setEnabled(selected.isValid());
}
void DuplicateFilesDialog::queueGroup(QStandardItem *group)
{
    if (!isCurrent(keeper(group))) return;
    const QString kept = group->data(Qt::UserRole + 1).toString();
    queue_->removePath(kept);
    for (int row = 0; row < group->rowCount(); ++row) {
        const auto *file = group->child(row, 0);
        const auto path = file->data(Qt::UserRole).toString();
        if (path != kept && isCurrent(file)) queue_->addPath(path);
    }
}
void DuplicateFilesDialog::queueExtras()
{
    for (int group = 0; group < model_->rowCount(); ++group) queueGroup(model_->item(group, 0));
    updateQueueStates();
}

QStandardItem *DuplicateFilesDialog::keeper(QStandardItem *group) const
{
    if (!group) return nullptr;
    const auto kept = group->data(Qt::UserRole + 1);
    for (int row = 0; row < group->rowCount(); ++row)
        if (group->child(row, 0)->data(Qt::UserRole) == kept) return group->child(row, 0);
    return nullptr;
}

bool DuplicateFilesDialog::isCurrent(const QStandardItem *file)
{
    if (!file) return false;
    const auto path = file->data(Qt::UserRole).toString();
    const auto identity = file->data(Qt::UserRole + 2).toMap();
    if (!identity.isEmpty() && captureIdentity(path) == identity) return true;
    ui_->status->setText(tr("A file changed after verification. Scan the folder again to refresh the results."));
    emit errorsReported({tr("%1: File changed after duplicate verification").arg(path)});
    return false;
}
