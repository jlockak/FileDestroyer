#pragma once
#include "analysis/duplicatefinder.h"
#include <QDialog>
#include <memory>

class QueueModel;
class QStandardItemModel;
class QStandardItem;
class QThread;
namespace Ui { class DuplicateFilesDialog; }
class DuplicateFilesDialog : public QDialog {
    Q_OBJECT
public:
    DuplicateFilesDialog(const std::shared_ptr<DiskNode> &root, QueueModel *queue, QWidget *parent = nullptr,
                         DuplicateCheck *check = nullptr);
    ~DuplicateFilesDialog() override;
signals:
    void errorsReported(const QStringList &errors);
private:
    void showResults(const DuplicateResult &result);
    void updateQueueStates();
    void queueExtras();
    void queueGroup(QStandardItem *group);
    bool isCurrent(const QStandardItem *file);
    QStandardItem *keeper(QStandardItem *group) const;
    std::unique_ptr<Ui::DuplicateFilesDialog> ui_;
    QueueModel *queue_;
    QStandardItemModel *model_;
    DuplicateCheck *check_;
};
