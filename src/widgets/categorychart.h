#pragma once
#include <QWidget>

class QAbstractItemModel;
class CategoryChart : public QWidget {
    Q_OBJECT
public:
    explicit CategoryChart(QWidget *parent = nullptr);
    void setModel(QAbstractItemModel *model);
protected:
    void paintEvent(QPaintEvent *event) override;
private:
    QAbstractItemModel *model_ = nullptr;
};
