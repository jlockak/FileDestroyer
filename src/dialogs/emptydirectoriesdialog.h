#pragma once
#include "analysis/emptydirscanner.h"
#include <QDialog>
#include <QMap>
#include <memory>

class QueueModel;
class QStandardItemModel;
class QThread;
namespace Ui { class EmptyDirectoriesDialog; }
class EmptyDirectoriesDialog : public QDialog {
    Q_OBJECT
public:
    EmptyDirectoriesDialog(const QString &path, QueueModel *queue, QWidget *parent = nullptr,
                           QMap<QString, QVariantMap> *scannedEmptyFolders = nullptr);
    ~EmptyDirectoriesDialog() override;
    bool filesRemoved() const { return !removedPaths_.isEmpty(); }
    QStringList removedPaths() const { return removedPaths_; }
signals:
    void errorsReported(const QStringList &errors);
private:
    void startScan();
    void deleteSelected();
    void showResults(const EmptyDirResult &result);
    void updateSelection();
    std::unique_ptr<Ui::EmptyDirectoriesDialog> ui_;
    QueueModel *queue_;
    QStandardItemModel *model_;
    QThread *worker_;
    bool selectingAll_ = false;
    QStringList removedPaths_;
    QString path_;
    QMap<QString, QVariantMap> *scannedEmptyFolders_;
    std::shared_ptr<std::atomic_bool> cancelled_;
};
