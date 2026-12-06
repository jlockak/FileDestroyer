#include "sunburstview.h"
#include "models/diskmodel.h"
#include "ui_SunburstTooltip.h"
#include <QApplication>
#include <QDrag>
#include <QMimeData>
#include <QMouseEvent>
#include <QPainter>
#include <QTimer>
#include <QVariantAnimation>

SunburstView::SunburstView(QWidget *parent) : QWidget(parent), transition_(new QVariantAnimation(this)),
    tooltip_(new QLabel(this)), refreshTimer_(new QTimer(this))
{
    setMinimumSize(300, 300);
    setMouseTracking(true);
    Ui::SunburstTooltip tooltipUi;
    tooltipUi.setupUi(tooltip_);
    tooltip_->setAttribute(Qt::WA_TransparentForMouseEvents);
    tooltip_->hide();
    refreshTimer_->setSingleShot(true);
    refreshTimer_->setInterval(80);
    connect(refreshTimer_, &QTimer::timeout, this, [this] {
        frameDirty_ = true;
        update();
    });
    transition_->setDuration(700);
    transition_->setStartValue(1.0);
    transition_->setEndValue(0.0);
    transition_->setEasingCurve(QEasingCurve::OutCubic);
    connect(transition_, &QVariantAnimation::valueChanged, this, [this] { update(); });
    connect(transition_, &QVariantAnimation::finished, this, [this] { previousFrame_ = {}; });
}
void SunburstView::setModel(QAbstractItemModel *model)
{
    if (model_) disconnect(model_, nullptr, this, nullptr);
    model_ = model;
    setRootIndex({});
    if (model_) connect(model_, &QAbstractItemModel::modelReset, this, [this] { setRootIndex({}); });
}
void SunburstView::setRootIndex(const QModelIndex &index, bool other)
{
    if (root_.isValid() && (root_ != index || showingOther_ != other) && index.isValid() && isVisible() && !frame_.isNull()) {
        previousFrame_ = frame_;
        transition_->start();
    } else {
        transition_->stop();
        previousFrame_ = {};
    }
    root_ = index;
    showingOther_ = other;
    tooltip_->hide();
    segments_.clear();
    refreshTimer_->stop();
    frameDirty_ = true;
    update();
}

void SunburstView::scheduleRefresh()
{
    if (!refreshTimer_->isActive()) refreshTimer_->start();
}

void SunburstView::paintEvent(QPaintEvent *)
{
    if (frameDirty_ || frame_.size() != size() * devicePixelRatioF() || frame_.devicePixelRatio() != devicePixelRatioF())
        renderFrame();
    QPainter painter(this);
    painter.drawPixmap(0, 0, frame_);
    if (!previousFrame_.isNull() && transition_->state() == QAbstractAnimation::Running) {
        painter.setOpacity(transition_->currentValue().toDouble());
        painter.drawPixmap(rect(), previousFrame_);
    }
}

void SunburstView::renderFrame()
{
    frameDirty_ = false;
    frame_ = QPixmap(size() * devicePixelRatioF());
    frame_.setDevicePixelRatio(devicePixelRatioF());
    frame_.fill(Qt::transparent);
    QPainter painter(&frame_);
    painter.setFont(font());
    painter.setRenderHint(QPainter::Antialiasing);
    segments_.clear();
    if (!model_ || !root_.isValid()) return;
    const double diameter = qMin(width(), height()) * 0.9;
    QRectF bounds((width() - diameter) / 2, (height() - diameter) / 2, diameter, diameter);
    drawChildren(painter, root_, 90, -360, 0, bounds);
    painter.setPen(palette().text().color());
    QFont font = painter.font(); font.setBold(true); font.setPointSize(font.pointSize() + 4); painter.setFont(font);
    const QRectF center(width() / 2.0 - diameter * .17, height() / 2.0 - 30, diameter * .34, 35);
    const QString title = showingOther_ ? tr("Other") : root_.data().toString();
    painter.drawText(center, Qt::AlignCenter, painter.fontMetrics().elidedText(title, Qt::ElideMiddle, int(center.width())));
    font.setBold(false); font.setPointSize(font.pointSize() - 4); painter.setFont(font);
    painter.drawText(center.translated(0, 30), Qt::AlignCenter,
                     formatSize(showingOther_ ? smallSliceTotal(root_) : root_.data(DiskRoles::Size).toULongLong()));
    if (tooltip_->isVisible()) showHover(hoverPoint_);
}

void SunburstView::drawChildren(QPainter &painter, const QModelIndex &parent, double start, double span, int depth, const QRectF &bounds)
{
    const auto directorySize = parent.data(DiskRoles::Size).toULongLong();
    const bool zoomedGroup = showingOther_ && depth == 0;
    const auto total = zoomedGroup ? smallSliceTotal(parent) : directorySize;
    if (!total || depth >= 2) return;
    static const QColor colors[] = {QColor("#ff79c6"), QColor("#bd93f9"), QColor("#8be9fd"), QColor("#50fa7b"), QColor("#f1fa8c"), QColor("#ffb86c"), QColor("#ff5555"), QColor("#3b82f6")};
    const double outer = depth == 0 ? .675 : 1.0;
    const double inner = depth == 0 ? .35 : .675;
    auto ringRect = [&](double factor) { const QSizeF s = bounds.size() * factor; return QRectF(bounds.center() - QPointF(s.width()/2, s.height()/2), s); };
    double angle = start;
    quint64 other = 0;
    auto draw = [&](double sweep, const QModelIndex &index, const QColor &color, const QString &name, quint64 size,
                    bool group = false, bool remainder = false) {
        QPainterPath wedge;
        QRectF outerRect = ringRect(outer), innerRect = ringRect(inner);
        wedge.arcMoveTo(outerRect, angle);
        wedge.arcTo(outerRect, angle, sweep);
        QPainterPath innerArc; innerArc.arcMoveTo(innerRect, angle + sweep);
        wedge.lineTo(innerArc.currentPosition());
        wedge.arcTo(innerRect, angle + sweep, -sweep);
        wedge.closeSubpath();
        painter.setPen(QPen(palette().window().color(), 2)); painter.setBrush(color); painter.drawPath(wedge);
        QString tooltip = QStringLiteral("<b>%1</b><br><span style='color:#3b82f6; font-family:monospace'>%2</span>")
                              .arg(name.toHtmlEscaped(), formatSize(size));
        if (index.isValid() || remainder) {
            const QString hint = group ? tr("Click to show smaller items")
                : remainder ? tr("See all smaller items in Contents")
                : index.data(DiskRoles::Directory).toBool()
                ? tr("Click to open, drag to Queue") : tr("Drag to Queue");
            tooltip += QStringLiteral("<br><small><i>%1</i></small>").arg(hint.toHtmlEscaped());
        }
        segments_.push_back({wedge, wedge.boundingRect(), QPersistentModelIndex(index), tooltip, group});
    };
    for (int row = 0; row < model_->rowCount(parent); ++row) {
        const QModelIndex child = model_->index(row, 0, parent);
        const auto size = child.data(DiskRoles::Size).toULongLong();
        const bool synthetic = child.data(DiskRoles::Synthetic).toBool();
        if (!size || (zoomedGroup && (synthetic || !isSmallSlice(size, directorySize)))) continue;
        const double fraction = static_cast<double>(size) / total;
        // Combine sub-pixel slices in the zoomed chart. Contents still lists every member.
        if (!synthetic && (zoomedGroup ? fraction < .001 : isSmallSlice(size, total))) {
            other += size;
            continue;
        }
        const double sweep = span * fraction;
        const QColor color = synthetic ? QColor("#4b5563") : colors[row % (sizeof(colors) / sizeof(colors[0]))];
        draw(sweep, synthetic ? QModelIndex() : child, depth && !synthetic ? color.lighter(125) : color,
             child.data().toString(), size);
        if (depth == 0) drawChildren(painter, child, angle, sweep, depth + 1, bounds);
        angle += sweep;
    }
    if (other) draw(span * static_cast<double>(other) / total, zoomedGroup ? QModelIndex() : parent,
                    QColor("#4b5563"), zoomedGroup ? tr("Smaller items") : tr("Other"), other, !zoomedGroup, zoomedGroup);
}

const SunburstView::Segment *SunburstView::segmentAt(const QPointF &point) const
{
    for (auto it = segments_.crbegin(); it != segments_.crend(); ++it)
        if (it->bounds.contains(point) && it->shape.contains(point)) return &*it;
    return nullptr;
}
void SunburstView::mousePressEvent(QMouseEvent *event)
{
    pressPosition_ = event->pos(); dragging_ = false; pressed_ = QModelIndex();
    pressedOther_ = false;
    tooltip_->hide();
    if (event->button() == Qt::LeftButton) {
        if (const auto *segment = segmentAt(event->position())) {
            pressed_ = segment->index;
            pressedOther_ = segment->other;
        }
    }
}
void SunburstView::mouseMoveEvent(QMouseEvent *event)
{
    if (!(event->buttons() & Qt::LeftButton)) {
        showHover(event->pos());
        return;
    }
    if (!pressed_.isValid() || (event->pos() - pressPosition_).manhattanLength() < QApplication::startDragDistance()) return;
    dragging_ = true;
    if (pressedOther_) return;
    auto *drag = new QDrag(this);
    auto *data = new QMimeData;
    data->setData("application/x-filedestroyer-path", pressed_.data(DiskRoles::Path).toString().toUtf8());
    drag->setMimeData(data);
    drag->exec(Qt::CopyAction);
    pressed_ = QModelIndex();
}
void SunburstView::mouseReleaseEvent(QMouseEvent *event)
{
    if (event->button() == Qt::LeftButton && !dragging_ && pressed_.isValid()) {
        const auto *segment = segmentAt(event->position());
        if (segment && segment->index == pressed_ && segment->other == pressedOther_) {
            if (pressedOther_) emit otherActivated(pressed_);
            else if (pressed_.data(DiskRoles::Directory).toBool()) emit directoryActivated(pressed_);
        }
    }
    pressed_ = QModelIndex();
}
void SunburstView::showHover(const QPoint &point)
{
    constexpr int offset = 14;
    constexpr int inset = 6;
    hoverPoint_ = point;
    const auto *segment = segmentAt(point);
    if (!segment) {
        tooltip_->hide();
        return;
    }
    if (tooltip_->text() != segment->tooltip || tooltip_->isHidden() || tooltip_->width() > width() - 2 * inset) {
        tooltip_->setText(segment->tooltip);
        const int tooltipWidth = qMin(qMin(300, width() - 2 * inset), tooltip_->sizeHint().width());
        tooltip_->resize(tooltipWidth, tooltip_->heightForWidth(tooltipWidth));
    }
    const int x = point.x() + offset + tooltip_->width() <= width() - inset
        ? point.x() + offset : point.x() - offset - tooltip_->width();
    const int y = point.y() + offset + tooltip_->height() <= height() - inset
        ? point.y() + offset : point.y() - offset - tooltip_->height();
    tooltip_->move(qMax(inset, x), qMax(inset, y));
    tooltip_->show();
}

void SunburstView::leaveEvent(QEvent *event)
{
    tooltip_->hide();
    QWidget::leaveEvent(event);
}

void SunburstView::changeEvent(QEvent *event)
{
    QWidget::changeEvent(event);
    if (event->type() == QEvent::StyleChange || event->type() == QEvent::PaletteChange || event->type() == QEvent::FontChange) {
        frameDirty_ = true;
        tooltip_->hide();
        update();
    }
}
