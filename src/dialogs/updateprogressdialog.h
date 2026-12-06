#pragma once
#include "updates/updatechecker.h"
#include <QDialog>
#include <memory>

class QThread;
namespace Ui { class UpdateProgressDialog; }
class UpdateProgressDialog : public QDialog {
    Q_OBJECT
public:
    UpdateProgressDialog(const QString &folder, const UpdateCheckResult &update, QWidget *parent = nullptr);
    ~UpdateProgressDialog() override;
    QString stagedPath() const { return stagedPath_; }
public slots:
    void reject() override;
private:
    std::unique_ptr<Ui::UpdateProgressDialog> ui_;
    QThread *worker_ = nullptr;
    std::shared_ptr<std::atomic_bool> cancelled_;
    QString stagedPath_;
};
