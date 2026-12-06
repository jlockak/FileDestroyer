#pragma once
#include <QHash>
#include <QStandardItemModel>
#include <functional>
#include <memory>

struct DiskNode;
struct DiskTree;
namespace QueueRoles {
enum { Path = Qt::UserRole, EmptyOnly, Size, Identity };
}
class QueueModel : public QStandardItemModel {
    Q_OBJECT
public:
    explicit QueueModel(QObject *parent = nullptr);
    QStringList mimeTypes() const override;
    bool dropMimeData(const QMimeData *data, Qt::DropAction action, int row, int column, const QModelIndex &parent) override;
    Qt::DropActions supportedDropActions() const override;
    Qt::ItemFlags flags(const QModelIndex &index) const override;
    void addPath(const QString &path);
    void addEmptyDirectory(const QString &path, const QVariantMap &identity);
    bool containsPath(const QString &path) const;
    void removePath(const QString &path);
    void setScanTree(const std::shared_ptr<DiskNode> &root);
    void setScanSnapshot(std::shared_ptr<const DiskTree> tree);
    void refreshSizes();
    void setProtectedConfirmation(const std::function<bool(const QString &)> &confirm);
    quint64 totalSize() const;
    static bool isProtectedPath(const QString &path);
private:
    void addEntry(const QString &path, bool emptyOnly, const QVariantMap &identity = {});
    std::shared_ptr<const DiskTree> tree_;
    std::function<bool(const QString &)> confirmProtected_;
};
