#pragma once
#include <QDialog>
#include <memory>
namespace Ui { class SettingsDialog; }
class SettingsDialog : public QDialog {
    Q_OBJECT
public:
    explicit SettingsDialog(const QString &updatePath, QWidget *parent = nullptr, bool autoCheckDuplicates = false);
    ~SettingsDialog() override;
    QString updatePath() const;
    bool autoCheckDuplicates() const;
private:
    std::unique_ptr<Ui::SettingsDialog> ui_;
};
