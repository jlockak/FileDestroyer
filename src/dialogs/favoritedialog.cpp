#include "favoritedialog.h"
#include "ui_FavoriteDialog.h"
#include <QFileDialog>
#include <QPushButton>
FavoriteDialog::FavoriteDialog(QWidget *parent) : QDialog(parent), ui_(std::make_unique<Ui::FavoriteDialog>())
{
    ui_->setupUi(this);
    auto updateSave = [this] {
        ui_->buttons->button(QDialogButtonBox::Save)->setEnabled(!name().isEmpty() && !path().isEmpty());
    };
    connect(ui_->nameEdit, &QLineEdit::textChanged, this, updateSave);
    connect(ui_->pathEdit, &QLineEdit::textChanged, this, updateSave);
    connect(ui_->browse, &QPushButton::clicked, this, [this] {
        const QString directory = QFileDialog::getExistingDirectory(this, tr("Choose a favorite folder"));
        if (!directory.isEmpty()) ui_->pathEdit->setText(directory);
    });
    connect(ui_->buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(ui_->buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    updateSave();
}
FavoriteDialog::~FavoriteDialog() = default;
QString FavoriteDialog::name() const { return ui_->nameEdit->text().trimmed(); }
QString FavoriteDialog::path() const { return ui_->pathEdit->text().trimmed(); }
