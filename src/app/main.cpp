#include "mainwindow.h"
#include <QApplication>

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);
    QApplication::setApplicationName("File Destroyer");
    MainWindow window;
    window.show();
    return app.exec();
}
