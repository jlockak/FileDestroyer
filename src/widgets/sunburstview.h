#pragma once
#include <QPersistentModelIndex>
#include <QWidget>
#include <QPainterPath>
#include <QPixmap>
class QVariantAnimation;
class QLabel;
class QTimer;

class QAbstractItemModel;
class SunburstView : public QWidget {
    Q_OBJECT
public:
    explicit SunburstView(QWidget *parent = nullptr);
    void setModel(QAbstractItemModel *model);
    void setRootIndex(const QModelIndex &index, bool other = false);
    void scheduleRefresh();
signals:
    void directoryActivated(const QModelIndex &index);
    void otherActivated(const QModelIndex &directory);
protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void leaveEvent(QEvent *event) override;
    void changeEvent(QEvent *event) override;
private:
    struct Segment { QPainterPath shape; QRectF bounds; QPersistentModelIndex index; QString tooltip; bool other; };
    void drawChildren(QPainter &painter, const QModelIndex &parent, double start, double span, int depth, const QRectF &bounds);
    const Segment *segmentAt(const QPointF &point) const;
    void renderFrame();
    void showHover(const QPoint &point);
    QAbstractItemModel *model_ = nullptr;
    QPersistentModelIndex root_;
    QVector<Segment> segments_;
    QPoint pressPosition_;
    QPersistentModelIndex pressed_;
    bool pressedOther_ = false;
    bool showingOther_ = false;
    bool dragging_ = false;
    QVariantAnimation *transition_;
    QLabel *tooltip_;
    QTimer *refreshTimer_;
    QPoint hoverPoint_;
    bool frameDirty_ = true;
    QPixmap frame_;
    QPixmap previousFrame_;
};
