#pragma once

#include "analysis/disknode.h"

#include <QAbstractItemModel>
#include <QHash>
#include <QMap>
#include <array>

struct DiskTree {
    explicit DiskTree(qsizetype entryCount);
    const DiskNode *find(const QString &path) const;
    bool remember(const DiskNode *node);
    void forget(const QString &path);
    qsizetype pathCount() const;
    std::shared_ptr<DiskNode> root;
    QMap<QString, QVariantMap> emptyFolders;
private:
    // Grow small tables independently so inserting live results never rehashes the entire tree.
    static constexpr size_t pathTableCount = 64;
    static size_t pathTable(const QString &path);
    std::array<QHash<QString, const DiskNode *>, pathTableCount> paths_;
};

struct ScanNodeUpdate;

namespace DiskRoles {
enum { Path = Qt::UserRole + 1, Size, Directory, LogicalSize, Inaccessible, Synthetic };
}

QString formatSize(quint64 size);
bool isSmallSlice(quint64 size, quint64 total);
quint64 smallSliceTotal(const QModelIndex &directory);
std::shared_ptr<DiskTree> indexDiskTree(const std::shared_ptr<DiskNode> &root, qsizetype entryCount = 0);
class DiskModel : public QAbstractItemModel {
    Q_OBJECT
public:
    explicit DiskModel(QObject *parent = nullptr);
    void setTree(const std::shared_ptr<DiskNode> &root);
    void setSnapshot(std::shared_ptr<DiskTree> tree);
    void beginScan(const QString &path);
    void appendScanBatch(const QList<ScanNodeUpdate> &batch);
    bool removePaths(const QStringList &paths, QMap<QString, quint64> &categories);
    QModelIndex indexForPath(const QString &path) const;
    QModelIndex index(int row, int column, const QModelIndex &parent = {}) const override;
    QModelIndex parent(const QModelIndex &index) const override;
    int rowCount(const QModelIndex &parent = {}) const override;
    int columnCount(const QModelIndex &parent = {}) const override;
    QVariant data(const QModelIndex &index, int role = Qt::DisplayRole) const override;
    QVariant headerData(int section, Qt::Orientation orientation, int role) const override;
    Qt::ItemFlags flags(const QModelIndex &index) const override;
    QStringList mimeTypes() const override;
    QMimeData *mimeData(const QModelIndexList &indexes) const override;
    Qt::DropActions supportedDragActions() const override;
private:
    QModelIndex nodeIndex(const DiskNode *node) const;
    std::shared_ptr<DiskTree> tree_;
};
