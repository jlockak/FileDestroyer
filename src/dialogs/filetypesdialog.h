#pragma once
#include <QDialog>
#include <QMap>
#include <memory>

namespace Ui { class FileTypesDialog; }
class FileTypesDialog : public QDialog {
    Q_OBJECT
public:
    explicit FileTypesDialog(const QMap<QString, quint64> &categories, QWidget *parent = nullptr);
    ~FileTypesDialog() override;
private:
    std::unique_ptr<Ui::FileTypesDialog> ui_;
};
