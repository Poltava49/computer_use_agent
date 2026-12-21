# Контракт собственного стенда macOS

Часть issue #10 и AC-09 [адаптера](macos-adapter.md). Стенд не входит
в автоматический запуск CI. Сборка не открывает окно и не запрашивает AX.

- F-01. CLI принимает только `--nonce UUID --state-file PATH`.
  Ошибка аргументов завершает процесс до создания NSApplication.
- F-02. Единственное окно имеет AXIdentifier `nonce:window`, единственный
  непосредственный AX child — custom checkbox `nonce:checkbox`.
  Начальное значение false, счётчик setter равен 0.
  Элемент явно возвращает AXEnabled=true, AXWindow и AXParent того же окна.
- F-03. Getter возвращает NSNumber 0 или 1. Setter допускает CFBoolean
  и целочисленный NSNumber 0/1. Строки, float, mixed-state отвергаются.
  Каждый вызов setter увеличивает writes, включая повтор того же desired
  и отвергнутый вход. Невалидный вход не меняет checked.
- F-04. Setter изменяет checked напрямую. AXPress не реализуется.
  Изменение публикует NSAccessibility valueChanged notification.
- F-05. Состояние `{checked: boolean, writes: integer}` атомарно записывается
  в отдельный private state-file после каждого setter. Начальная запись
  служит readiness: публикуется на следующем AppKit turn после установки
  nonce окна, contentView, makeKeyAndOrderFront, layout и display.
  До готовности иерархии state-file отсутствует.
  До первого файла задаётся umask 077; файл имеет права 0600.
  Ошибка записи завершает приложение. Диагностика не содержит пути/nonce.
- F-06. Закрытие окна завершает процесс. Новое окно не создаётся.

Проверка сборки выполнена Apple Swift 5.10, arm64:

```sh
xcrun swiftc -module-cache-path /private/tmp/cua-swift-module-cache \
  -framework AppKit -framework ApplicationServices \
  tests/fixtures/CheckboxApp.swift -o /private/tmp/cua-checkbox-app
```

Проверка семантики AX и внешнего счётчика требует отдельно разрешённого
live запуска. До него writable AXValue не считается подтверждённым.
