#include "queuedelegate.h"
#include "models/diskmodel.h"
#include "models/queuemodel.h"
#include <QAbstractItemView>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QToolTip>

QSize QueueDelegate::sizeHint(const QStyleOptionViewItem &option, const QModelIndex &) const
{
    return {0, qMax(56, 2 * option.fontMetrics.height() + 16)};
}

QRect QueueDelegate::actionRect(const QRect &row, Action action)
{
    constexpr int buttonSize = 28;
    const int rightInset = action == Action::Reveal ? buttonSize + 11 : 8;
    return {row.right() + 1 - rightInset - buttonSize, row.center().y() - buttonSize / 2,
            buttonSize, buttonSize};
}

QueueDelegate::Action QueueDelegate::actionAt(const QRect &row, const QPoint &point)
{
    if (actionRect(row, Action::Remove).contains(point)) return Action::Remove;
    if (actionRect(row, Action::Reveal).contains(point)) return Action::Reveal;
    return Action::None;
}

void QueueDelegate::paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const
{
    const bool selected = option.state.testFlag(QStyle::State_Selected);
    const bool hovered = option.state.testFlag(QStyle::State_MouseOver);
    const bool enabled = option.state.testFlag(QStyle::State_Enabled);
    const auto colors = enabled ? QPalette::Active : QPalette::Disabled;
    const QColor accent(dark_ ? "#fca5a5" : "#b91c1c");
    const QColor muted(dark_ ? "#9ca9bc" : "#64748b");
    const QColor border(dark_ ? "#344155" : "#dce3ec");

    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setPen(selected ? accent : hovered && enabled ? QColor(dark_ ? "#76505a" : "#e7a9a9") : border);
    painter->setBrush(QColor(selected ? (dark_ ? "#30202c" : "#fff1f2") : (dark_ ? "#101827" : "#ffffff")));
    painter->drawRoundedRect(QRectF(option.rect).adjusted(.5, .5, -.5, -.5), 8, 8);

    painter->setFont(option.font);
    const QString name = index.data().toString();
    const QString size = formatSize(index.data(QueueRoles::Size).toULongLong());
    const int textLeft = option.rect.left() + 12;
    const int textWidth = actionRect(option.rect, Action::Reveal).left() - textLeft - 6;
    const int centerY = option.rect.center().y();
    const QRect nameRect(textLeft, centerY - option.fontMetrics.height() - 1, textWidth, option.fontMetrics.height());
    painter->setPen(option.palette.color(colors, QPalette::Text));
    painter->drawText(nameRect, Qt::AlignVCenter, option.fontMetrics.elidedText(name, Qt::ElideMiddle, textWidth));

    QFont sizeFont = option.font;
    sizeFont.setFamily(QStringLiteral("monospace"));
    if (sizeFont.pointSizeF() > 8) sizeFont.setPointSizeF(sizeFont.pointSizeF() - 1);
    painter->setFont(sizeFont);
    painter->setPen(muted);
    painter->drawText(QRect(textLeft, centerY + 2, textWidth, painter->fontMetrics().height()),
                      Qt::AlignVCenter, size);

    const QPointF revealCenter = QRectF(actionRect(option.rect, Action::Reveal)).center();
    painter->setPen(QPen(QColor(enabled && (hovered || selected) ? (dark_ ? "#93bbfa" : "#1d4ed8") : muted),
                         1.4, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
    painter->setBrush(Qt::NoBrush);
    QPainterPath eye;
    eye.moveTo(revealCenter + QPointF(-7, 0));
    eye.quadTo(revealCenter + QPointF(0, -10), revealCenter + QPointF(7, 0));
    eye.quadTo(revealCenter + QPointF(0, 10), revealCenter + QPointF(-7, 0));
    painter->drawPath(eye);
    painter->drawEllipse(revealCenter, 2, 2);

    const QPointF removeCenter = QRectF(actionRect(option.rect, Action::Remove)).center();
    painter->setPen(QPen(enabled && (hovered || selected) ? accent : muted, 1.6, Qt::SolidLine, Qt::RoundCap));
    painter->drawLine(removeCenter + QPointF(-4, -4), removeCenter + QPointF(4, 4));
    painter->drawLine(removeCenter + QPointF(4, -4), removeCenter + QPointF(-4, 4));
    painter->restore();
}

bool QueueDelegate::editorEvent(QEvent *event, QAbstractItemModel *, const QStyleOptionViewItem &option,
                                const QModelIndex &index)
{
    if (!option.state.testFlag(QStyle::State_Enabled)) return false;
    const auto type = event->type();
    if (type != QEvent::MouseButtonPress && type != QEvent::MouseButtonRelease && type != QEvent::MouseButtonDblClick)
        return false;
    const auto *mouse = static_cast<QMouseEvent *>(event);
    if (mouse->button() != Qt::LeftButton) return false;
    const auto action = actionAt(option.rect, mouse->position().toPoint());
    if (type == QEvent::MouseButtonPress) {
        pressedAction_ = action;
        pressedIndex_ = action == Action::None ? QModelIndex() : index;
        return action != Action::None;
    }
    if (type == QEvent::MouseButtonDblClick) return action != Action::None;

    const bool consumed = pressedAction_ != Action::None;
    const auto requested = pressedIndex_ == index && action == pressedAction_ ? action : Action::None;
    pressedAction_ = Action::None;
    pressedIndex_ = QModelIndex();
    if (requested == Action::Reveal) emit revealRequested(index);
    if (requested == Action::Remove) emit removeRequested(index);
    return consumed;
}

bool QueueDelegate::helpEvent(QHelpEvent *event, QAbstractItemView *view, const QStyleOptionViewItem &option,
                              const QModelIndex &index)
{
    const auto action = actionAt(option.rect, event->pos());
    if (action == Action::None) return QStyledItemDelegate::helpEvent(event, view, option, index);
    QToolTip::showText(event->globalPos(), action == Action::Reveal ? tr("Reveal in file manager") : tr("Remove from Queue"),
                       view->viewport(), actionRect(option.rect, action));
    return true;
}
