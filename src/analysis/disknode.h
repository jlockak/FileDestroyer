#pragma once

#include <QString>
#include <QVariantMap>
#include <memory>
#include <vector>

struct DiskNode {
    QString path;
    QString name;
    quint64 size = 0;
    quint64 logicalSize = 0;
    bool directory = false;
    bool inaccessible = false;
    bool synthetic = false;
    bool contentsComplete = false;
    bool emptyTree = false;
    QVariantMap identity;
    std::vector<std::shared_ptr<DiskNode>> children;
    DiskNode *parent = nullptr;
    int row = 0;
};

inline void updateEmptyTree(DiskNode &node)
{
    node.emptyTree = node.contentsComplete && !node.identity.isEmpty();
    if (!node.emptyTree) return;
    for (const auto &child : node.children) {
        if (!child->synthetic && !child->emptyTree) {
            node.emptyTree = false;
            break;
        }
    }
}

inline bool largestDiskNodeFirst(const std::shared_ptr<DiskNode> &a, const std::shared_ptr<DiskNode> &b)
{
    return a->size == b->size ? a->name < b->name : a->size > b->size;
}
