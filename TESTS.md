# Результаты проверки

На Python 3.12 прошли 15 тестов. Отдельная проверка smoke_smtp.py запускала обработчик в новом процессе и принимала одно запланированное письмо локально. Письмо не пришло раньше срока. В Chromium при ширине 390 px и зоне Europe/Vienna проверены вход, настройки, создание списка, импорт, черновик, выбор времени, перенос и отмена. Проверка типов серверных модулей, Ruff и сборка Docker прошли. Windows, публикация в интернете и подключение к SendPulse не проверялись.

## Вывод автоматических тестов

~~~text
test_cancel (test_mail.Test.test_cancel) ... ok
test_concurrent (test_mail.Test.test_concurrent) ... ok
test_csv (test_mail.Test.test_csv) ... ok
test_immediate_and_test_email (test_mail.Test.test_immediate_and_test_email) ... ok
test_mail (test_mail.Test.test_mail) ... ok
test_move (test_mail.Test.test_move) ... ok
test_past (test_mail.Test.test_past) ... ok
test_pause_resume (test_mail.Test.test_pause_resume) ... ok
test_personalize (test_mail.Test.test_personalize) ... ok
test_rate (test_mail.Test.test_rate) ... ok
test_retry (test_mail.Test.test_retry) ... ok
test_schedule_restart (test_mail.Test.test_schedule_restart) ... ok
test_unique (test_mail.Test.test_unique) ... ok
test_unsub (test_mail.Test.test_unsub) ... ok
test_web (test_mail.Test.test_web) ... ok

----------------------------------------------------------------------
Ran 15 tests in 0.461s

OK
~~~
