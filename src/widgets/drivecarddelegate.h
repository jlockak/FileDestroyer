#pragma once
#include <QStyledItemDelegate>
#include <memory>

namespace Ui { class DriveCard; }
namespace DriveRoles {
enum { Path = Qt::UserRole, Favorite, Total, Available, Status };
enum FavoriteStatus { Checking, Online, Offline };
}
class DriveCardDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    explicit DriveCardDelegate(QWidget *parent);
    ~DriveCardDelegate() override;
    void setDark(bool dark);
    void paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const override;
    QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override;
private:
    QWidget *card_;
    std::unique_ptr<Ui::DriveCard> ui_;
    bool dark_ = true;
};
