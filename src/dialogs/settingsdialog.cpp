#include "settingsdialog.h"
#include "ui_SettingsDialog.h"
#include "updates/updatechecker.h"
#include "app/appversion.h"
#include <QThread>
#include <QMessageBox>

SettingsDialog::SettingsDialog(const QString &updatePath, QWidget *parent, bool autoCheckDuplicates)
    : QDialog(parent), ui_(std::make_unique<Ui::SettingsDialog>())
{
    ui_->setupUi(this);
    ui_->updatePath->setText(updatePath);
    ui_->autoCheckDuplicates->setChecked(autoCheckDuplicates);
    ui_->versionLabel->setText(tr("Application Version: %1").arg(applicationVersion()));
    connect(ui_->aboutQt, &QPushButton::clicked, this, [this] { QMessageBox::aboutQt(this); });
    connect(ui_->updatePath, &QLineEdit::textChanged, this, [this] { ui_->updateStatus->clear(); });
    connect(ui_->checkUpdates, &QPushButton::clicked, this, [this] {
        const QString folder = ui_->updatePath->text().trimmed();
        ui_->checkUpdates->setEnabled(false);
        ui_->updateStatus->setText(tr("Checking for updates…"));
        auto *thread = new QThread;
        auto *worker = new UpdateCheckWorker(folder, applicationVersion());
        worker->moveToThread(thread);
        connect(thread, &QThread::started, worker, &UpdateCheckWorker::run);
        connect(worker, &UpdateCheckWorker::finished, this, [this, folder](const UpdateCheckResult &result) {
            ui_->checkUpdates->setEnabled(true);
            if (ui_->updatePath->text().trimmed() != folder) return;
            if (!result.error.isEmpty()) ui_->updateStatus->setText(result.error);
            else if (result.available)
                ui_->updateStatus->setText(tr("Version %1 is available. Save the folder to show the update on the dashboard.").arg(result.latestVersion));
            else ui_->updateStatus->setText(tr("No newer version was found."));
        });
        connect(worker, &UpdateCheckWorker::finished, thread, &QThread::quit);
        connect(worker, &UpdateCheckWorker::finished, worker, &QObject::deleteLater);
        connect(thread, &QThread::finished, thread, &QObject::deleteLater);
        thread->start();
    });
    connect(ui_->buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(ui_->buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
}
SettingsDialog::~SettingsDialog() = default;
QString SettingsDialog::updatePath() const { return ui_->updatePath->text().trimmed(); }
bool SettingsDialog::autoCheckDuplicates() const { return ui_->autoCheckDuplicates->isChecked(); }
