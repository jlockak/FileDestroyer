#pragma once
#include <QPersistentModelIndex>
#include <QStyledItemDelegate>

class QueueDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    explicit QueueDelegate(QObject *parent = nullptr) : QStyledItemDelegate(parent) {}
    void setDark(bool dark) { dark_ = dark; }
    QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override;
    void paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const override;
    bool editorEvent(QEvent *event, QAbstractItemModel *model, const QStyleOptionViewItem &option,
                     const QModelIndex &index) override;
    bool helpEvent(QHelpEvent *event, QAbstractItemView *view, const QStyleOptionViewItem &option,
                   const QModelIndex &index) override;
signals:
    void revealRequested(const QModelIndex &index);
    void removeRequested(const QModelIndex &index);
private:
    enum class Action { None, Reveal, Remove };
    static QRect actionRect(const QRect &row, Action action);
    static Action actionAt(const QRect &row, const QPoint &point);
    Action pressedAction_ = Action::None;
    QPersistentModelIndex pressedIndex_;
    bool dark_ = true;
};
