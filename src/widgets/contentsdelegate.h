#pragma once
#include <QStyledItemDelegate>

class ContentsDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    explicit ContentsDelegate(QObject *parent = nullptr) : QStyledItemDelegate(parent) {}
    QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override;
    void paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const override;
};
