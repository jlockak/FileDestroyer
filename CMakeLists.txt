cmake_minimum_required(VERSION 3.21)
project(FileDestroyer LANGUAGES CXX)

include(GNUInstallDirs)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTOUIC ON)
set(CMAKE_AUTORCC ON)
set(CMAKE_AUTOUIC_SEARCH_PATHS "${CMAKE_CURRENT_SOURCE_DIR}/ui")

if(UNIX AND NOT APPLE)
    find_program(FILEDESTROYER_PATCHELF patchelf)
    if(FILEDESTROYER_PATCHELF)
        set(QT_DEPLOY_USE_PATCHELF ON)
        set(QT_DEPLOY_PATCHELF_EXECUTABLE "${FILEDESTROYER_PATCHELF}")
    endif()
endif()

find_package(Qt6 6.6.1 REQUIRED COMPONENTS Widgets)

set(filedestroyer_sources
    src/app/appsettings.cpp src/app/appsettings.h
    src/app/mainwindow.cpp src/app/mainwindow.h
    src/app/appversion.h

    src/analysis/diskscanner.cpp src/analysis/diskscanner.h
    src/analysis/duplicatefinder.cpp src/analysis/duplicatefinder.h
    src/analysis/emptydirscanner.cpp src/analysis/emptydirscanner.h
    src/analysis/disknode.h

    src/models/diskmodel.cpp src/models/diskmodel.h
    src/models/queuemodel.cpp src/models/queuemodel.h

    src/platform/cleanup.cpp src/platform/cleanup.h
    src/platform/favoriteprobe.cpp src/platform/favoriteprobe.h
    src/platform/revealpath.cpp src/platform/revealpath.h
    src/platform/nativepath.h

    src/updates/updatechecker.cpp src/updates/updatechecker.h

    src/dialogs/duplicatefilesdialog.cpp src/dialogs/duplicatefilesdialog.h
    src/dialogs/emptydirectoriesdialog.cpp src/dialogs/emptydirectoriesdialog.h
    src/dialogs/favoritedialog.cpp src/dialogs/favoritedialog.h
    src/dialogs/filetypesdialog.cpp src/dialogs/filetypesdialog.h
    src/dialogs/settingsdialog.cpp src/dialogs/settingsdialog.h
    src/dialogs/updateprogressdialog.cpp src/dialogs/updateprogressdialog.h

    src/widgets/categorychart.cpp src/widgets/categorychart.h
    src/widgets/contentsdelegate.cpp src/widgets/contentsdelegate.h
    src/widgets/drivecarddelegate.cpp src/widgets/drivecarddelegate.h
    src/widgets/queuedelegate.cpp src/widgets/queuedelegate.h
    src/widgets/sunburstview.cpp src/widgets/sunburstview.h

    ui/ContentsMenu.ui
    ui/DriveCard.ui
    ui/DuplicateFilesDialog.ui
    ui/EmptyDirectoriesDialog.ui
    ui/FavoriteDialog.ui
    ui/FavoriteMenu.ui
    ui/FileTypesDialog.ui
    ui/MainWindow.ui
    ui/SettingsDialog.ui
    ui/SunburstTooltip.ui
    ui/UpdateProgressDialog.ui
    ui/resources.qrc
)

source_group(TREE "${CMAKE_CURRENT_SOURCE_DIR}" FILES
    src/app/main.cpp
    tests/native_tests.cpp
    ${filedestroyer_sources}
)

qt_add_executable(FileDestroyer src/app/main.cpp ${filedestroyer_sources})
target_link_libraries(FileDestroyer PRIVATE Qt6::Widgets)
if(UNIX AND NOT APPLE)
    foreach(plugin Qt6::QOffscreenIntegrationPlugin Qt6::QWaylandIntegrationPlugin)
        if(TARGET ${plugin})
            qt_import_plugins(FileDestroyer INCLUDE ${plugin})
        endif()
    endforeach()
endif()
target_include_directories(FileDestroyer PRIVATE src)

if(UNIX AND NOT APPLE)
    set_target_properties(FileDestroyer PROPERTIES INSTALL_RPATH "$ORIGIN/../${CMAKE_INSTALL_LIBDIR}")
endif()
if(WIN32)
    enable_language(RC)
    configure_file(ui/windows.rc.in ${CMAKE_CURRENT_BINARY_DIR}/windows.rc @ONLY)
    target_sources(FileDestroyer PRIVATE ${CMAKE_CURRENT_BINARY_DIR}/windows.rc)
    set_target_properties(FileDestroyer PROPERTIES WIN32_EXECUTABLE TRUE)
endif()
install(TARGETS FileDestroyer RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(FILES ${CMAKE_CURRENT_SOURCE_DIR}/LICENSE.txt DESTINATION ${CMAKE_INSTALL_DATADIR}/FileDestroyer)
find_path(FILEDESTROYER_QT_LICENSE_DIR
          NAMES LGPL-3.0-only.txt LICENSE.LGPL3
          HINTS "${QT6_INSTALL_PREFIX}/licenses" "${QT6_INSTALL_PREFIX}/share/licenses/qt6-base")
if(FILEDESTROYER_QT_LICENSE_DIR)
    install(DIRECTORY "${FILEDESTROYER_QT_LICENSE_DIR}/"
            DESTINATION ${CMAKE_INSTALL_DATADIR}/FileDestroyer/licenses/qt)
else()
    message(WARNING "Qt license files were not found. Set FILEDESTROYER_QT_LICENSE_DIR before packaging.")
endif()
if(UNIX AND NOT APPLE AND Qt6_VERSION VERSION_GREATER_EQUAL 6.10)
    qt_generate_deploy_app_script(TARGET FileDestroyer OUTPUT_SCRIPT deploy_script
                                  INCLUDE_PLUGINS qoffscreen qwayland
                                  POST_EXCLUDE_REGEXES ".*/libc[.]so.*" ".*/libm[.]so.*" ".*/libpthread[.]so.*" ".*/libdl[.]so.*" ".*/librt[.]so.*" ".*/libresolv[.]so.*" ".*/ld-linux.*"
                                  NO_UNSUPPORTED_PLATFORM_ERROR)
else()
    qt_generate_deploy_app_script(TARGET FileDestroyer OUTPUT_SCRIPT deploy_script
                                  NO_UNSUPPORTED_PLATFORM_ERROR)
endif()
install(SCRIPT ${deploy_script})

include(CTest)
if(BUILD_TESTING)
    find_package(Qt6 6.6.1 REQUIRED COMPONENTS Test)
    qt_add_executable(FileDestroyerTests tests/native_tests.cpp ${filedestroyer_sources})
    target_include_directories(FileDestroyerTests PRIVATE src)
    target_link_libraries(FileDestroyerTests PRIVATE Qt6::Widgets Qt6::Test)
    add_test(NAME FileDestroyerTests COMMAND FileDestroyerTests)
    set_tests_properties(FileDestroyerTests PROPERTIES ENVIRONMENT "QT_QPA_PLATFORM=offscreen")
endif()
