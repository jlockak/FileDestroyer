#include "updateprogressdialog.h"
#include "ui_UpdateProgressDialog.h"
#include "models/diskmodel.h"
#include <QElapsedTimer>
#include <QThread>
#include <QDir>
#include <QFileInfo>

UpdateProgressDialog::UpdateProgressDialog(const QString &folder, const UpdateCheckResult &update, QWidget *parent)
    : QDialog(parent), ui_(std::make_unique<Ui::UpdateProgressDialog>()), cancelled_(std::make_shared<std::atomic_bool>(false))
{
    ui_->setupUi(this);
    connect(ui_->cancel, &QPushButton::clicked, this, &UpdateProgressDialog::reject);
    auto result = std::make_shared<StagedUpdate>();
    auto token = cancelled_;
    worker_ = QThread::create([this, folder, update, result, token] {
        QElapsedTimer timer;
        timer.start();
        *result = stageInstaller(folder, update, token.get(), [this, &timer](qint64 copied, qint64 total) {
            if (timer.elapsed() < 100 && copied < total) return;
            timer.restart();
            QMetaObject::invokeMethod(this, [this, copied, total] {
                ui_->progress->setRange(0, 100);
                ui_->progress->setValue(total > 0 ? int((double(copied) / total) * 100) : 100);
                ui_->status->setText(tr("Copied %1 of %2").arg(formatSize(quint64(copied)), formatSize(quint64(qMax<qint64>(0, total)))));
            }, Qt::QueuedConnection);
        });
    });
    connect(worker_, &QThread::finished, this, [this, result, token] {
        worker_->deleteLater();
        worker_ = nullptr;
        if (token->load()) {
            if (!result->path.isEmpty()) QDir(QFileInfo(result->path).absolutePath()).removeRecursively();
            QDialog::reject();
            return;
        }
        if (!result->error.isEmpty()) {
            ui_->status->setText(result->error);
            ui_->progress->hide();
            ui_->cancel->setText(tr("Close"));
            ui_->cancel->setEnabled(true);
            return;
        }
        stagedPath_ = result->path;
        ui_->installStep->setEnabled(true);
        ui_->status->setText(tr("Starting the installer…"));
        accept();
    });
    worker_->start();
}
UpdateProgressDialog::~UpdateProgressDialog()
{
    cancelled_->store(true);
    if (worker_) { worker_->wait(); delete worker_; }
}
void UpdateProgressDialog::reject()
{
    if (!worker_) { QDialog::reject(); return; }
    cancelled_->store(true);
    ui_->status->setText(tr("Cancelling…"));
    ui_->cancel->setEnabled(false);
}
