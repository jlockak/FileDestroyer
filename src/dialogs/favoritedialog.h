#pragma once
#include <QDialog>
#include <memory>
namespace Ui { class FavoriteDialog; }
class FavoriteDialog : public QDialog {
    Q_OBJECT
public:
    explicit FavoriteDialog(QWidget *parent = nullptr);
    ~FavoriteDialog() override;
    QString name() const;
    QString path() const;
private:
    std::unique_ptr<Ui::FavoriteDialog> ui_;
};
