#include "categorychart.h"
#include "models/diskmodel.h"
#include <QAbstractItemModel>
#include <QPainter>
#include <algorithm>

CategoryChart::CategoryChart(QWidget *parent) : QWidget(parent) { setMinimumHeight(180); }
void CategoryChart::setModel(QAbstractItemModel *model) { model_ = model; update(); }
void CategoryChart::paintEvent(QPaintEvent *)
{
    QPainter painter(this);
    painter.setRenderHint(QPainter::Antialiasing);
    if (!model_ || model_->rowCount() == 0) return;
    const int count = model_->rowCount();
    quint64 maximum = 0;
    for (int row = 0; row < count; ++row)
        maximum = std::max(maximum, model_->index(row, 1).data(Qt::UserRole).toULongLong());
    const QRectF area = rect().adjusted(55, 15, -15, -45);
    if (area.width() <= 0 || area.height() <= 0) return;
    painter.setPen(palette().mid().color());
    painter.drawLine(area.bottomLeft(), area.bottomRight());
    painter.setPen(palette().text().color());
    painter.drawText(QRectF(0, area.top() - 5, 50, 20), Qt::AlignRight | Qt::AlignVCenter, formatSize(maximum));
    painter.drawText(QRectF(0, area.bottom() - 15, 50, 20), Qt::AlignRight | Qt::AlignVCenter, formatSize(0));
    const double slot = area.width() / count;
    for (int row = 0; row < count; ++row) {
        const auto value = model_->index(row, 1).data(Qt::UserRole).toULongLong();
        const double height = maximum ? area.height() * static_cast<double>(value) / maximum : 0;
        QRectF bar(area.left() + slot * row + slot * .18, area.bottom() - height, slot * .64, height);
        QLinearGradient gradient(bar.topLeft(), bar.bottomLeft());
        gradient.setColorAt(0, QColor("#8b5cf6")); gradient.setColorAt(1, QColor("#3b82f6"));
        painter.setPen(Qt::NoPen); painter.setBrush(gradient); painter.drawRoundedRect(bar, 4, 4);
        painter.setPen(palette().text().color());
        const QString label = painter.fontMetrics().elidedText(model_->index(row, 0).data().toString(), Qt::ElideRight, int(slot) - 4);
        painter.drawText(QRectF(area.left() + slot * row, area.bottom() + 7, slot, 25), Qt::AlignHCenter | Qt::AlignTop, label);
    }
}
