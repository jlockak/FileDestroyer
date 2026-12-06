#include "contentsdelegate.h"
#include "models/diskmodel.h"
#include <QPainter>

QSize ContentsDelegate::sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const
{
    const QSize base = QStyledItemDelegate::sizeHint(option, index);
    return {base.width() + (index.column() == 0 ? 24 : 8), qMax(38, base.height() + 12)};
}

void ContentsDelegate::paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const
{
    if (index.column() != 0) {
        QStyledItemDelegate::paint(painter, option, index);
        return;
    }
    static const QColor colors[] = {QColor("#ff79c6"), QColor("#bd93f9"), QColor("#8be9fd"), QColor("#50fa7b"),
                                    QColor("#f1fa8c"), QColor("#ffb86c"), QColor("#ff5555"), QColor("#3b82f6")};
    QStyleOptionViewItem shifted = option;
    shifted.rect.adjust(24, 0, 0, 0);
    QStyledItemDelegate::paint(painter, shifted, index);
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setPen(Qt::NoPen);
    painter->setBrush(index.data(DiskRoles::Synthetic).toBool() ? QColor("#4b5563") : colors[index.row() % 8]);
    painter->drawEllipse(QPoint(option.rect.left() + 12, option.rect.center().y()), 5, 5);
    painter->restore();
}
