#include "filetypesdialog.h"
#include "ui_FileTypesDialog.h"
#include "models/diskmodel.h"
#include <QHeaderView>
#include <QStandardItemModel>
#include <algorithm>

FileTypesDialog::FileTypesDialog(const QMap<QString, quint64> &categories, QWidget *parent)
    : QDialog(parent), ui_(std::make_unique<Ui::FileTypesDialog>())
{
    ui_->setupUi(this);
    auto *model = new QStandardItemModel(this);
    model->setHorizontalHeaderLabels({tr("Category"), tr("Size")});
    QList<QPair<QString, quint64>> sorted;
    for (auto it = categories.cbegin(); it != categories.cend(); ++it) sorted.append({it.key(), it.value()});
    std::sort(sorted.begin(), sorted.end(), [](const auto &a, const auto &b) {
        return a.second == b.second ? a.first < b.first : a.second > b.second;
    });
    for (const auto &category : sorted) {
        auto *name = new QStandardItem(category.first);
        auto *size = new QStandardItem(formatSize(category.second));
        size->setData(QVariant::fromValue(category.second), Qt::UserRole);
        model->appendRow({name, size});
    }
    ui_->table->setModel(model);
    ui_->table->horizontalHeader()->setDefaultAlignment(Qt::AlignLeft | Qt::AlignVCenter);
    ui_->table->horizontalHeader()->setSectionResizeMode(0, QHeaderView::Stretch);
    ui_->table->horizontalHeader()->setSectionResizeMode(1, QHeaderView::ResizeToContents);
    ui_->table->verticalHeader()->hide();
    ui_->chart->setModel(model);
    connect(ui_->buttonBox, &QDialogButtonBox::rejected, this, &QDialog::reject);
}
FileTypesDialog::~FileTypesDialog() = default;
