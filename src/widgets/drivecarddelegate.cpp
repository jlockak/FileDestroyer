#include "drivecarddelegate.h"
#include "ui_DriveCard.h"
#include "models/diskmodel.h"
#include <QPainter>
#include <QListView>
#include <QStyle>

DriveCardDelegate::DriveCardDelegate(QWidget *parent)
    : QStyledItemDelegate(parent), card_(new QWidget(parent)), ui_(std::make_unique<Ui::DriveCard>())
{
    ui_->setupUi(card_);
    card_->hide();
}
DriveCardDelegate::~DriveCardDelegate() { delete card_; }
void DriveCardDelegate::setDark(bool dark) { dark_ = dark; }
QSize DriveCardDelegate::sizeHint(const QStyleOptionViewItem &option, const QModelIndex &) const
{
    const auto *view = qobject_cast<const QListView *>(option.widget);
    if (view && view->gridSize().isValid()) return view->gridSize() - QSize(18, 18);
    return {270, 132};
}
void DriveCardDelegate::paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const
{
    const bool favorite = index.data(DriveRoles::Favorite).toBool();
    const qint64 total = index.data(DriveRoles::Total).toLongLong();
    const qint64 available = index.data(DriveRoles::Available).toLongLong();
    const int status = index.data(DriveRoles::Status).toInt();
    const bool offline = favorite && status == DriveRoles::Offline;
    const bool hasCapacity = !offline && total > 0 && available >= 0;
    const int percent = hasCapacity ? qBound(0, int((double(total - available) / total) * 100), 100) : 0;
    const bool selected = option.state & QStyle::State_Selected;
    const QString background = dark_ ? QStringLiteral("#1f2937") : QStringLiteral("#ffffff");
    const QString foreground = offline ? (dark_ ? QStringLiteral("#9ca3af") : QStringLiteral("#6b7280"))
                                       : (dark_ ? QStringLiteral("#f3f4f6") : QStringLiteral("#111827"));
    const QString secondary = dark_ ? QStringLiteral("#9ca3af") : QStringLiteral("#6b7280");
    const QString border = selected ? QStringLiteral("#3b82f6") : (dark_ ? QStringLiteral("#374151") : QStringLiteral("#e5e7eb"));
    const QString accent = percent > 90 ? QStringLiteral("#ef4444") : QStringLiteral("#3b82f6");
    card_->setStyleSheet(QStringLiteral(
        "QWidget { color: %1; background: transparent; }"
        "QFrame#card { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 %2,stop:1 %7); border: 1px solid %3; border-radius: 10px; }"
        "QLabel#path, QLabel#usage, QLabel#available { color: %4; font-size: 11px; }"
        "QProgressBar { background: %5; border: 0; border-radius: 4px; }"
        "QProgressBar::chunk { background: %6; border-radius: 4px; }")
        .arg(foreground, background, border, secondary, dark_ ? QStringLiteral("#374151") : QStringLiteral("#e5e7eb"), accent, dark_ ? QStringLiteral("#202c3a") : QStringLiteral("#f8fafc")));
    const QRect cardRect = option.rect;
    card_->resize(cardRect.size());
    ui_->name->setText(ui_->name->fontMetrics().elidedText(index.data().toString(), Qt::ElideRight, qMax(30, cardRect.width() - 78)));
    ui_->path->setText(ui_->path->fontMetrics().elidedText(index.data(DriveRoles::Path).toString(), Qt::ElideMiddle, qMax(30, cardRect.width() - 78)));
    ui_->icon->setPixmap(QIcon(favorite ? QStringLiteral(":/images/favorite.png") : QStringLiteral(":/images/drive.png")).pixmap(21, 21));
    QString usage;
    if (hasCapacity) usage = tr("%1% Used").arg(percent);
    else if (offline) usage = tr("Offline");
    else if (favorite && status == DriveRoles::Checking) usage = tr("Checking…");
    else usage = tr("Capacity unavailable");
    ui_->usage->setText(usage);
    ui_->available->setText(hasCapacity ? tr("%1 free of %2").arg(formatSize(quint64(available)), formatSize(quint64(total))) : QString());
    ui_->capacity->setVisible(hasCapacity);
    ui_->capacity->setValue(percent);
    card_->ensurePolished();
    card_->layout()->activate();
    painter->save();
    painter->translate(option.rect.topLeft());
    card_->render(painter);
    painter->restore();
}
