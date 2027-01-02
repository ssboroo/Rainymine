# Rainymine хөгжүүлэлт ба хүлээн авах нотолгоо

Энэ жагсаалт нь [үйлдвэрлэлийн долоон чиглэл](PRODUCTION_READINESS.mn.md), [хүлээн авах нөхцөл](../ACCEPTANCE.md), [хөгжүүлэлтийн төлөвлөгөө](../ROADMAP.md) болон [нийтлэх шалгуур](../release/RELEASE_CHECKLIST.mn.md)-ыг хянахад зориулагдсан. Мөрүүдийн ажлын хэмжээ ялгаатай. Тэнцсэн тестийн тоог бүтээгдэхүүний дүйцлийн хувь болгон ашиглахгүй.

Нийт бүтээгдэхүүний функциональ хөгжүүлэлтийг [тусдаа 30 багцын матриц](FUNCTIONAL_DEVELOPMENT.mn.md)-аар хэмжинэ; дараах 14 мөр нь production/independent acceptance бөгөөд ижил хэмжүүр биш.

Дараагийн өөрчлөлт бүрд холбогдох мөрийн төлөв, огноо, тест, PR эсвэл тайлангийн холбоосыг шинэчилнэ. Тухайн хувилбарын шалгалт алдаатай бол өмнөх хувилбарын нотолгоог хадгалж, мөрийг дахин нээнэ. Хөндлөнгийн үнэлгээ шаардсан мөрийг зөвхөн хянагчийн зөвшөөрлөөр хаана.


## 2026-12-29 · F06/D03 холбоотой дискэн сангийн нөөц

- Main [4c0bf72](https://github.com/ssboroo/Rainymine/commit/4c0bf7208d6c519ae0b94f0fe97e5bd2f27b7533)-ийн
  [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52421747441)
  амжилттай. PR #29–40 merged; [#41](https://github.com/ssboroo/Rainymine/pull/41)-ийн
  exact head 9abe964-ийн Windows CI [52422472545](https://github.com/ssboroo/Rainymine/actions/runs/52422472545)
  Geometry/file/scene test үеэр cancelled, дараагийн алхмууд skipped.
  Ижил build job дахин ажиллуулсан; эхлэхэд pending тул #41-д merge хийгээгүй.
  Draft #27 хэвээр. Шинэ өөрчлөлт current main-аас тусдаа салбар дээр.
- **Мэргэжлийн хэрэгсэл → Төслийн багц → Төслийн бүрэн багц хадгалах…**
  (.rmpack) нь linked .rmdb бүрийг SQLite `mode=ro` connection-аар уншиж,
  backup эхлэхээс өмнө read transaction тогтооно. Committed WAL snapshot
  орно, uncommitted / дараа committed өөрчлөлт орохгүй. Эх зам алга болсон
  үед хоосон DB үүсгэхгүй; destination хувийн snapshot-д л
  `journal_mode=DELETE` тогтооно. WAL/shm тусдаа файлыг zip-д оруулахгүй.
  Pinned page_count × page_size төсөвт бодитоор тооцно (5 GB хязгаар хэвээр).
- Гэмтсэн түүхийн/undo schema, байхгүй/сөрөг revision cursor-г
  `quick_check` OK байсан ч татгалзана. SHA256, CRS/нэгж, atomic pack
  replace ба restore destination cleanup хэвээр. Энэ нь schema-level
  шалгалт, бүх history-ийн утгын хараат бус аудит биш.
- [6 шинэ regression](../tests/test_project_pack_snapshot.py):
  50,000 synthetic блок, Unicode/# зам, идэвхтэй WAL writer backup
  дундуур commit хийх, эх main hash, grade 0/NULL, redo/undo, дан .rmdb,
  missing source race, цуцлалт, WAL хэмжээ, гэмтсэн schema/cursor.
  5 өмнөх pack + 4 project/history + 18 core = **33/33** Linux дээр тэнцсэн.
- 1,000,000 synthetic блок, SQLite 3.55.0 / Python 3.12.16:
  create 1.978 с, export 1.415 с, restore 0.278 с,
  standalone snapshot 42,348,544 B, .rmpack 4,839,313 B,
  peak RSS 82.6 MiB, reopened 1,000,000 blocks, quick_check OK,
  ID0 grade=0/ore. CPU/file benchmark; 10/50 сая, бодит Windows/power-loss
  баталгаа биш.
- [SQLite Online Backup API](https://sqlite.org/c3ref/backup_finish.html),
  [WAL](https://sqlite.org/wal.html), [SQLite public-domain copyright](https://sqlite.org/copyright.html)
  ашигласан; Python-ийн байгаа sqlite3-ийг дахин ашиглав.
  Шинэ dependency/гуравдагч талын код/лиценз/secret өөрчлөөгүй.
- **Хязгаар:** autosave нь .rmine төслийн JSON snapshot хэвээр, .rmdb-ийн
  автомат backup биш. Тиймээс чухал засварын өмнө/дараа .rmpack хадгалж,
  шинэ хавтсанд сэргээж шалгана; store бүр тусдаа snapshot, cross-DB
  transaction биш; local filesystem, disk-full/power-loss ба физик Windows
  шалгалт үлдсэн. F06/D03 partial; 17/30 = 56.7% функциональ,
  1/14 = 7.1% production. Хувь өсгөөгүй.


| ID | Хэмжиж шалгах үр дүн | Төлөв ба нотолгоо |
|---|---|---|
| D01 | Хоёр төрлийн блокийн харьцуулалтаар давхар таарсан төвөөс буруу зөвшөөрсөн мөр 0. Жишиг мөрийн дараалал үр дүнд нөлөөлөхгүй. | Локал болон [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/51223914944) тэнцсэн. [PR №30](https://github.com/ssboroo/Rainymine/pull/30), [7 тест](../tests/test_reference_pairing.py) |
| D02 | Хоёр өөр координатын систем эсвэл агуулгын нэгжтэй эх сурвалжийг зөрүүтэй гэж тэмдэглэж, дүнг зөвшөөрөхөөс өмнө шийдвэрлэнэ. Тохирсон ба зөрсөн жишээ тус бүрээр шалгана. | Зарласан CRS/нэгжийн 11 тест болон [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/51253091355) тэнцсэн. Бодит өгөгдөл болон UI баталгаа үлдсэн. |
| D03 | 50,000 блоктой төслийг хадгалах, нээх, буцаах, сэргээхэд ID, NULL, нэгж, агуулга өөрчлөгдөхгүй. Диск дүүрэх болон бичилт тасрахад сүүлийн бүтэн хуулбар уншигдана. | Хэсэгчилсэн. [PR №33-ын 50,000 блок, Undo/Redo Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52035696469) тэнцсэн. [Recovery зэрэг process-ийн mutation lock](../tests/test_recovery_concurrency.py) Linux дээр тэнцсэн. Main-ийн [Windows CI 52133427945](https://github.com/ssboroo/Rainymine/actions/runs/52133427945) тэнцсэн. Идэвхтэй session lease [PR #38 Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52199540416) тэнцэж main-д нэгтгэсэн. Гар ажиллагаатай .rmpack linked DB snapshot: read-only, pinned committed WAL, history schema, source race, cancellation [6 regression](../tests/test_project_pack_snapshot.py) локал тэнцсэн (шинэ PR). Autosave-д .rmdb бүрэн оруулах, бодит диск/power-loss ба хуучин build-тай зэрэг ажиллах үлдсэн. |
| G01 | Хагарал, атираа, давтагдсан судлын тус тусын хяналтын огтлолд буруу бүс дамнасан холбоос 0. Заагийн зөрүүг метрээр тайлагнаж, геологичийн урьдчилан тогтоосон хүлцэлтэй тулгана. | Хэсэгчилсэн. [Хиймэл загвар](../tests/test_geology_review.py) |
| G02 | Кригингийн цооног хасах хяналтаар өөрийн цооногийн сорьц ашигласан тохиолдол 0. Домэйн бүрийн bias, RMSE, стандартчилсан алдаа, таамаггүй тоог хянагчийн жишигтэй тулгана. | Хэсэгчилсэн. [Кригингийн жишээ](REVIEW_WORKFLOW.mn.md), [бүсийн тест](../tests/test_cross_validation_zones.py) |
| C01 | Ил уурхайн мөргөцөг, налуу зам, далд малталтын тус бүр нэг хараат бус CAD жишээнд урт, налуу, эзлэхүүн ба мөргөлдөөний зөрүүг тайлагнана. | Хэсэгчилсэн. Геометрийн томьёоны тест болон [DXF нэгж/WCS-ийн 9 regression](../tests/test_dxf_units.py) Linux-д тэнцсэн; [гадаад CAD/дрон сангийн лицензийн үнэлгээ](EXTERNAL_CAD_PHOTOGRAMMETRY.mn.md). Main-ийн Windows CI 52133427945 тэнцсэн; бодит CAD жишиг үлдсэн. |
| M01 | Олборлох дараалал, овоолго, тээвэр, тэжээлийн хүчин чадлыг зөрчсөн үе 0. Тонн, металл, мөнгөн урсгалын балансыг уурхайн инженерийн жишигтэй тулгана. | Хэсэгчилсэн. [Үеийн тооцоо](../tests/test_geology_review.py) |
| P01 | 10 ба 50 сая блоктой торын уншилт, хадгалалт, дахин нээлт, цуцлалт бүрд гэмтсэн файл 0. Тогтоосон төхөөрөмж дээр RAM, FPS, хариу өгөх хугацааг бүртгэнэ. | Дискэн [10 сая](benchmarks/linked-strata-10m-linux.json), [50 сая](benchmarks/linked-strata-50m-linux.json) хэмжилт бий. [XYZ 3D түүвэр ба эх ID-ийн regression](DISK_PREVIEW_3D.mn.md) тэнцсэн. Үндсэн 3D workspace-д 100,000 хүртэл эх блокийн read-only overlay, world registration ба camera fit [regression](../tests/test_disk_workspace_overlay.py) Linux дээр тэнцсэн. Үндсэн scene-ийн [disk-only эх ID/төвийн хэмжилт](../tests/test_disk_workspace_pick.py) локал тэнцсэн. Хөдөлгөөний LOD болон [засварын дараах шинэчлэлтийн нотолгоо](DISK_PREVIEW_3D.mn.md) нэмэгдсэн. Огтлол, гаднын өөрчлөлт, бодит 10/50 сая блокийн интерактив Windows/FPS шалгалт үлдсэн. |
| U01 | Монгол, Англи хэл тус бүрд 100, 150, 200 хувийн дэлгэцийн өсгөлтөөр 4K дээр далд команд, тасарсан гарчиг 0. Цонх салгах, буцаах, сонголт, хэмжилтийг шалгана. | Хэсэгчилсэн. [Интерфейсийн тест](../tests/test_review_ui.py) |
| A01 | Зөвшөөрөөгүй команд, цуцлалт, алдаатай команд төслийг өөрчлөхгүй. Зөвшөөрсөн өөрчлөлт бүр аудиттай, нэг буцаалтаар сэргээгдэнэ. Сүлжээгүй горимоор давтана. | [Командын тест](../tests/test_agent_commands.py). Туршилтын хэрэглэгчийн хяналт үлдсэн. |
| W01 | Бодит Windows 10 ба 11, хоёр GPU ба CPU дүрслэл дээр суулгах, шинэчлэх, буцаах, хадгалах, устгах дараалалд төсөл алдагдахгүй. | [Төхөөрөмжийн тайлан](../rainymine/device_check.py) гардаг. Бодит төхөөрөмжийн баримт хүлээгдэж байна. |
| R01 | EXE болон суулгагчийн гарын үсэг, хугацааны тамга батлагдсан. Эзэмшигчийн лицензээр идэвхжүүлж сунгасан. Түгээлтийн нөхцөл болон нийтлэх хуудасны бүх мөр нотолгоотой. | [Нийтлэх шалгуур](../release/RELEASE_CHECKLIST.mn.md) нээлттэй. |
| V01 | Зөвшөөрөлтэй бодит ордын Micromine эсвэл Leapfrog жишгийг ижил нэгж, координат, тулгуур, хүлцлээр тулгана. Тайлбаргүй зөрүү 0, хараат бус геологичийн огноо, гарын үсэгтэй дүгнэлт шаардлагатай. | [Хянагчийн заавар](EXTERNAL_VALIDATION.md). Бодит жишиг болон дүгнэлт хүлээгдэж байна. |
| V02 | Байгууллагын туршилтаар геологич, инженер тус бүр импорт → загвар → хуваарь → тайланг дуусгаж баталгаажуулна. Шийдээгүй өгөгдөл алдагдал 0. | Туршилтын акт хүлээгдэж байна. |

## 2026-12-27 · D03 дискэн блок сангийн зэрэг Undo/Redo

- Шинэ суурь main `63e8417` — [Windows CI 52072888515](https://github.com/ssboroo/Rainymine/actions/runs/52072888515) амжилттай. [PR №34 recovery mutation lock](https://github.com/ssboroo/Rainymine/pull/34), `2d3dc96` — [Windows CI 52073049212](https://github.com/ssboroo/Rainymine/actions/runs/52073049212) тэнцсэн, нэгтгэгдээгүй. Түүнтэй давхцахгүйгээр main-аас салбарлав. PR №27 мөн нээлттэй.
- Өмнөх `.rmdb` Undo/Redo нь cursor/revision-г write transaction эхлэхээс өмнө уншдаг байсан. Хоёр бодит SQLite connection-ийн дарааллыг BEGIN-ийн яг өмнө тогтоож давтан гаргахад сүүлийн засварын оронд өмнөх засвар буцаж, cursor зөрөв. Redo нь зэрэг шинэ салбар үүсэхэд байхгүй болсон redo-г амжилттай гэж мэдээлэв. Мөн өөрийн эхлүүлээгүй transaction-ийг rollback хийж байв. Өмнөх код 6 тестийн 5 алдаатай нөхцөлд (журналын 4 subtest, caller transaction 1) унав.
- Одоо `BEGIN IMMEDIATE`-г history уншихаас түрүүлж авна. Cursor, revision, block update нэг transaction; Undo/Redo хийх revision байхгүй бол lock суллаж False буцаана. BEGIN амжилтгүй бол эхлүүлээгүй transaction-д хүрэхгүй. Алдаатай update бүр rollback хийнэ. Энэ нь хамтын сангийн **хамгийн сүүлийн commit**-ийг буцаах дүрэм, нэг хэрэглэгчийн хувийн түүх биш.
- [6 шинэ regression](../tests/test_disk_history_concurrency.py): DELETE/WAL журнал, зэрэг edit/undo/redo, busy writer, caller transaction, cursor update дээрх бодит SQLite trigger алдаа, хоосон түүх. 100×100×5 буюу 50,000 блок бүхий `.rmdb` дээр бүх блокийн ID, координат, хэмжээ, NULL/0/1.25 g/t, нягт, Unicode домэйн, metadata, revisions, changes-ийг Undo/Redo/reopen дараа тулгаж, `PRAGMA quick_check` ok болохыг шалгав. Linux x86_64, Python 3.12.16, SQLite 3.55.0; project-ийн тогтоосон NumPy 2.2.6, SciPy 1.15.3, pyproj 3.7.1. Шинэ 6 тест 0.802 с; өмнөх DiskModel 6, ProjectPack 5, Core 18, нийт **35 тест** тэнцэв. Хугацаа бүх шинэ тестийнх; SLA биш. Windows CI энэ өөрчлөлтөд тусдаа.
- [SQLite transaction](https://www.sqlite.org/lang_transaction.html), [Python sqlite3](https://docs.python.org/3.11/library/sqlite3.html), [SQLite лиценз](https://www.sqlite.org/copyright.html), [release history](https://www.sqlite.org/changes.html) шалгав. SQLite core public domain; бэлэн CPython sqlite3-ийг ашиглав. Шинэ сан/хувилбарын dependency, формат, лиценз өөрчлөөгүй. Түгээх Windows build-ийн SQLite runtime болон security/notice inventory-г R01 дээр тусад нь шалгана.
- D03 **хэсэгчилсэн хэвээр**: идэвхтэй recovery session lease, disk-full/power-loss, `.rmdb` нөөцийн тасалдлын matrix, stale UI, физик Windows болон 10/50 сая блокийн интерактив туршилт үлдсэн. Одоогийн 14 хэмжигдэхүйц мөрөөс бүрэн нотлогдсон D01 нэг мөр; энэ тооллого бүтээгдэхүүний функциональ дүйцлийн хувь биш.

## 2026-12-23 · D01

Суурь [PR №29](https://github.com/ssboroo/Rainymine/pull/29), `63d9dba`. [Суурь Windows угсралт](https://github.com/ssboroo/Rainymine/actions/runs/51146575254) тэнцсэн. Тухайн засварын Windows үр дүнг тусдаа PR-ийн Checks хэсгээс шалгана.

Өмнө нь геометрийн шалгалтаар нэг блокт хоёр мөр таарвал эхний мөр тэнцэж, нийт тайлан унадаг байв. Мөн нэг мөр нь хоёр блоктой таарах үед нөгөө мөрийн давхар хамаарлыг орхиж байв. Хуучин код дээр эхний таван тестээс эдгээр хоёр нь унасан.

Шинэ шалгалтыг төслийн үндсэн хавтсаас ажиллуулна.

```bash
python -m unittest discover -s tests -p "test_reference_pairing.py" -v
```

- Шинэ 7 тест локал орчинд тэнцсэн. 500 тогтмол эхлэлтэй санамсаргүй багцын хариу бүх зайг тооцсон хяналттай таарсан.
- 50,000 төвийн туршилтад 1 м хүлцлээр бүгд давхацсан тул 0 хос, 0.000001 м хүлцлээр 50,000 зөв хос гарсан. Энэ нь зөвхөн төв тааруулах алгоритмын шалгалт.
- CSV, геометр, жишиг харьцуулалт болон хараат бус хяналтын багцтай холбоотой нийт 31 тест (шинэ долоог оруулан) тэнцсэн. Бодит ордын дүгнэлт гараагүй.

## 2026-12-23 · D02

Суурь [PR №30](https://github.com/ssboroo/Rainymine/pull/30), `cfb05ec`. [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/51223914944) амжилттай дууссан. PR №29, №30 нэгтгэгдээгүй.

- Ижил тоон координат, агуулгатай мөрд өөр CRS/нэгж зарлахад хуучин хоёр харьцуулагч хоёулаа numerical_pass=True буцааж байсныг давтан шалгав. Одоо `crs`, `grade_unit` баганыг хамтад нь шалгаж, зөрүүтэй үед тооцооллыг эхлүүлэхгүй.
- Шинэ 11 тест тэнцэв. EPSG/WKT, өөр UTM бүс, %, ppm, g/t, хоосон ба холимог мөр, градус/фут/нийлмэл CRS, хуучин CSV, HTML болон CLI-г шалгав. 2 ба 1000 мөрийн CRS задлалтын дуудлагын тоо ижил.
- Холбогдох нийт 36 тест Linux дээр тэнцэв. Орон нутгийн орчинд VTK сцений нэг нэмэлт тестийг ажиллуулаагүй. GUI, Windows болон түгээлтийн шалгалтыг шинэ PR-ийн Checks хэсгээс хянана.
- pyproj==3.7.1 (MIT, PROJ-ийн MIT маягийн лицензийн текст дугуй багцад байна) төслийн одоо байгаа хамаарал. [CRS API](https://pyproj4.github.io/pyproj/3.7.1/api/crs/crs.html)-г ашиглав. [Pint](https://github.com/hgrecco/pint) нэгж хувиргалтын хэрэгтэй сан боловч энэ шалгалтад зөвшөөрөгдөх гурван нэгжийг яг тулгах тул нэмэлт хамаарал оруулаагүй. Бэлэн түгээлтийн лицензийн мэдэгдлийг эцэслэн шалгах ажил R01-д хэвээр.
- CRS/нэгжийн зарлалгүй хуучин CSV тоон үр дүн гаргах боломжтой ч мета өгөгдөл unverified гэж тэмдэглэнэ. Бодит CRS, өндрийн систем, нэгж, эх сурвалжийг мэргэжилтэн тусад нь баталгаажуулна.

Дараагийн ээлжид өмнөх PR-ийн шалгалтыг нягтлаад D03-ийн төслийн хадгалалт, сэргээх нөхцөлийг өргөжүүлнэ.

## 2026-12-23 · D03 сэргээх lifecycle

Суурь [PR №31](https://github.com/ssboroo/Rainymine/pull/31), `129fc64`. Түүний [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/51253091355) амжилттай дууссан.

- Өөр session-ийн recovery-г сэргээсний дараа амжилттай Save хийсэн ч хуучин recovery файл үлдэж, дараагийн эхлэлээр хуучин хувилбарыг дахин санал болгох боломжтой байв.
- Сэргээх үед баталгаажсан snapshot-ийг одоогийн session-д atomic хуулж дууссаны дараа хуучин эхийг цэвэрлэнэ. Шинэ хуулалтын бичилт алдагдвал хуучин бүтэн snapshot хэвээр үлдэнэ.
- Хоёр regression тест нь амжилттай adopt → Save lifecycle-ийн дараа stale candidate 0 болох, disk-full алдаанд цорын ганц бүтэн snapshot хадгалагдахыг шалгана.
- Энэ өөрчлөлт 50,000 блокийн хадгалалт, бодит төхөөрөмж дээрх process/power тасалдал, `.rmdb` тусдаа нөөцлөлтийг баталгаажуулаагүй.

Дараагийн ээлжид D03-ийн 50,000 блоктой ID/NULL/нэгж round-trip болон тасалдлын matrix-ийг өргөжүүлнэ.

## 2026-12-23 · D03 Windows recovery UI regression

- [Windows CI (PR №32, 2d0f3e9)](https://github.com/ssboroo/Rainymine/actions/runs/51272124811) нь 420 тест ажиллуулаад нэг хуучин UI assertion-д унасан: сонгосон хуучин snapshot Save-ийн дараа үлдэх ёстой гэж шалгаж байсан. Шинэ lifecycle-д энэ snapshot зөвхөн бүтэн шинэ хуулбар бичигдсэний дараа цэвэрлэгдэнэ.
- Шинэ UI тест сэргээсний дараа одоогийн backup-ийн агуулга ба эхийн замыг уншиж, Save As-ийн дараа хоёр recovery generation цэвэрлэгдсэн, эх .rmine болон сонгоогүй session-ийн файл байт бүрээр хэвээр, restart-д зөвхөн сонгоогүй нөөц үлдсэнийг шалгана. Бичилт амжилтгүй бол UI алдааг үзүүлж, ажиллаж буй төсөл, Undo history, эх/current snapshot хэвээр үлдэх regression нэмэв.
- Өөрийн current/previous snapshot-ийн замыг `..` зэрэг өөр бичлэгтэй замаар дамжуулахад guard алгасагдаж файлыг устгах эрсдэл байсныг хоёр subtest-ээр хуучин код дээр давтан гаргав. Resolved замаар харьцуулж өөр нөөцийг өөрт нь adopt хийхээс хамгаална.
- GitHub-ийн яг тухайн commit-ийн эх кодоор Linux дээр PySide6 6.8.3 offscreen (mock render) орчинд хуучин UI failure-г давтан гаргав. Засварын дараа `python -m unittest discover -s tests -p "test_foundations.py" -v` (24 тест), `python -m unittest discover -s tests -p "test_core.py" -v` (18 тест) тэнцсэн. Энэ нь бодит Windows төхөөрөмж болон power-loss баталгаа биш; шинэ Windows CI-г PR-ийн Checks-ээс шалгана.
- [Qt 6.8 QSaveFile](https://doc.qt.io/qtforpython-6.8/PySide6/QtCore/QSaveFile.html) нь atomic write хувилбар боловч core recovery-г GUI-аас хараат болгохгүй, одоо байгаа atomic_write болон Python pathlib ашиглаж буй хамгаалалтыг хадгалав. Шинэ dependency, upstream код, лицензийн зөвшөөрлийн өөрчлөлт оруулаагүй. [Qt for Python лиценз](https://doc.qt.io/qtforpython-6.8/licenses.html)-ийн аль хэдийн хэрэглэж буй PySide6 багцын түгээлтийн нөхцөл, гуравдагч талын notice-ийг R01 дээр эзэмшигч хянана.

Дараагийн ээлжид шинэ Windows CI-ийг шалгана. D03-ийн 50,000 блок бүхий ID/NULL/нэгжийн save/load/undo/recovery matrix, process/power тасалдал, зэрэг ажиллаж буй session болон устгал амжилтгүй болох нөхцөл үлдсэн.

## 2026-12-27 · D03 алдаанд тэсвэртэй Undo/Redo ба 50,000 блок

- Суурь PR №32, `8ab1ba4`: [Windows CI 51338604552](https://github.com/ssboroo/Rainymine/actions/runs/51338604552) амжилттай (геометр/файл/scene, desktop smoke, EXE, installer, release kit). Энэ нь шинэ өөрчлөлтийн CI биш.
- Өмнөх код Undo/Redo-ийн эх snapshot-ийг decode/encode дуусахаас өмнө pop, шинэ засварын үед redo-г pack дуусахаас өмнө clear хийдэг байсан. Алдаа гарах таван subtest өмнөх хувилбар дээр унав. Одоо дараагийн snapshot амжилттай бэлэн болсны дараа stack өөрчлөгдөнө. Гэмтсэн compressed bytes, зориуд үүсгэсэн pack алдаа, retry ба count/byte budget-ийг шалгав.
- 100×100×5 тогтмол хиймэл тор (50,000 блок, source ID, Unicode домэйн, NULL/0/1.25 g/t, EPSG:32648) дээр Save/Load → Undo/Redo → recovery rotation → шинэ snapshot-ийн `os.replace` алдаа → restart/adopt → Save As-ийн бүх project dictionary-г тулгав. Өмнөх хоёр recovery generation болон эх .rmine байт бүрээр хэвээр, түр файл 0; сэргээсэн сонгосон нөөц амжилттай хадгалсны дараа цэвэрлэгдсэн. Сонгоогүй previous үеийг хадгалсан.
- Linux x86_64, Python 3.12.16, NumPy 2.3.5, zlib runtime 1.4: `python -m unittest discover -s tests -p test_project_history_integrity.py -v` — 4 тест (5 алдааны subtest орсон), 17.756 секунд; `python -m unittest discover -s tests -p test_core.py -v` — 18 тест, 1.127 секунд. Хугацаа тухайн орчны бүх тестийн хугацаа; RAM/FPS болон Windows SLA биш. Шинэ dependency нэмээгүй.
- [Python 3.11 zlib API](https://docs.python.org/3.11/library/zlib.html), [zlib лиценз](https://zlib.net/zlib_license.html) (одоогийн CPython-д ашиглагддаг шахалтын сан) шалгасан. [SQLite atomic commit](https://sqlite.org/atomiccommit.html), [upstream copyright](https://www.sqlite.org/copyright.html) нь том төслийн ирээдүйн дискэн transaction-д хэрэгтэй; Rainymine аль хэдийн .rmdb-д SQLite ашигладаг. Энэ жижиг засварт шинэ хадгалалтын архитектур эсвэл сан нэмээгүй, формат/лиценз өөрчлөөгүй.
- D03-г бүрэн хаагаагүй: бодит диск дүүрэлт, process/power-loss, зэрэг session, тусдаа .rmdb нөөц, бодит Windows төхөөрөмжийн матриц үлдсэн. 50,000 блокийн synthetic амжилт нь 10/50 сая блок болон бодит ордын баталгаа биш.

## 2026-12-27 · D03 зэрэг process-ийн recovery mutation lock

- Суурь [PR №33](https://github.com/ssboroo/Rainymine/pull/33), `0c31ec7`: [Windows CI 52035696469](https://github.com/ssboroo/Rainymine/actions/runs/52035696469) амжилттай (геометр/файл/scene, desktop smoke, packaged EXE, installer). Эзэмшигчийн 2026-12-27-ны тодорхой зөвшөөрлөөр CI тэнцсэн PR №29–33-ыг main-д тус тус нэгтгэв. Шинэ main `63e8417`-ийн tree нь `0c31ec7`-той ижил; [main push CI](https://github.com/ssboroo/Rainymine/actions/runs/52072888515) үргэлжилж байна. PR №27 CI цуцлагдсан тул оруулаагүй. Энэ өөрчлөлтийн суурь шинэ main.
- Хоёр бодит process-ийн deterministic race: adopter Selected snapshot уншаад хуулж амжаагүй үед writer Newest snapshot нийтэлсэн. Хуучин код source.unlink хийхэд Newest устаж, adopter болон previous хоёулаа Selected байсан.
- Нэг local recovery хавтасны write/adopt/clear нь тогтвортой `.mutation.lock` дээр OS exclusive, nonblocking lock хэрэглэдэг болгов. Adopt-ийн уншилт → хуулалт → source cleanup нэг lock-д; зэрэг mutation OSError өгнө, өөрчлөлт хийхгүй. Lock file өөрийг нь устгахгүй; хэвийн unlock, process дуусвал OS release. Save/close үед завгүй cleanup бол өмнөх recovery үлдэж болно. New/Demo команд завгүй бол одоогийн төслийг хэвээр үлдээн алдааг харуулна.
- [Regression](../tests/test_recovery_concurrency.py): 2 process-ийн race, lock эзэмшигчийг kill хийхэд дараагийн оролдлого амжилттай, бичилтийн алдааны дараах retry, New/Demo-ийн алдааны хамгаалалт. Linux x86_64 Python 3.12.16, PySide6 6.8.3; 4 шинэ тест (1.527 с), 4 өмнөх history/50,000 блокийн тест (13.383 с), 18 core тест (0.606 с), нийт 26 тэнцсэн. UI командын тест нь бодит Window method/guard болон mock QMessageBox, бүтэн дэлгэцийн rendering биш. Windows msvcrt салбарыг шинэ CI-аас батална.
- [Python msvcrt](https://docs.python.org/3.11/library/msvcrt.html) ба [fcntl](https://docs.python.org/3.11/library/fcntl.html), [Microsoft lock release](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-lockfileex)-ийн баримтыг шалгав. [filelock](https://github.com/tox-dev/filelock) cross-platform сангийн хувилбар үнэлсэн (upstream одоогийн MIT metadata, шинэ хувилбаруудын security өөрчлөлтүүдтэй); энэ жижиг засварт нэмэлт dependency/copy шаардлагагүй тул stdlib хэрэглэв. Төслийн лиценз, түгээлтийн нөхцөлийг өөрчлөөгүй.
- Хязгаар: зөвхөн энэ хамгаалалтыг хэрэглэдэг Rainymine процессууд, нэг local filesystem. Idle боловч амьд session-ийг сэргээхээс хориглох lifetime lease, хуучин build, сүлжээний share, гадны бичигч, бодит disk-full/power-loss, .rmdb snapshot тусдаа шалгалт шаардлагатай. D03 бүрэн хаагдаагүй.


## 2026-12-28 · D03 идэвхтэй session-ийн recovery хамгаалалт, функциональ аудит

- Суурь main [f6e5b18](https://github.com/ssboroo/Rainymine/commit/f6e5b188d69322e2d7f8f52f1312e4d5c72038bd); PR №32, 34–37 нэгтгэгдсэн, [main Windows CI 52133427945](https://github.com/ssboroo/Rainymine/actions/runs/52133427945) амжилттай (source болон packaged тус бүр 451 тест, installer). №27 нь хуучин draft; merge хийгээгүй.
- Суурь кодыг хоёр тусдаа Python process-оор давтахад idle амьд session-ийн current/previous нөөц өөр process-д recovery candidate болж, adopt-ийн дараа эх session амьд боловч эх snapshot устсан. Mutation lock дангаараа idle session-ийг хамгаалахгүй.
- Шинэ lifetime OS lease-г анхны GUI mutation-ээс хаалт хүртэл барина. Candidate жагсаалт болон adopt дахин шалгана; headless mutation нь мөн түр session lock авна. Завгүй бол файл дээр өөрчлөлт хийхгүй. Lease сулрахад жинхэнэ process termination-ийн дараа snapshot сэргээх боломжтой. Cancel close-д lease хадгалагдана. Snapshot format өөрчлөгдөөгүй. Хуучин build-тай зэрэг ажиллуулах, .rmdb тусдаа backup, физик power-loss баталгаа биш.
- Python 3.12.16/Linux, PySide6 6.8.3 offscreen: `test_recovery_concurrency.py` 8, `test_measurement_workflow.py` 1 (mock world-position 3-4-12 → 13 m, ΔZ 12 m, miss/reset), `test_core.py` 18, `test_project_history_integrity.py` 4 (50,000 block save/undo/interrupted replacement), нийт **31 тест амжилттай**. 3D хэмжилтийн тест нь байгаа workflow-ийн аудитыг нэмсэн; GPU gesture/FPS тест биш. Шинэ Windows head CI-г PR дээр шалгана.
- [Python fcntl](https://docs.python.org/3.11/library/fcntl.html), [msvcrt](https://docs.python.org/3.11/library/msvcrt.html), [Python лиценз](https://docs.python.org/3.11/license.html) — одоо ашиглаж буй CPython стандарт сангийн OS lock. [Portalocker](https://github.com/WoLpH/portalocker) нь cross-platform хувилбар боловч одоогийн хоёр платформын жижиг lock helper-д нэмэлт dependency шаардлагагүй; тус сангийн код/багц оруулаагүй, арилжааны түгээлтэд зөвшөөрсөн гэж үзээгүй. Dependency, project/license permissions, secret өөрчлөгдөөгүй; нэмэлт supply-chain эрсдэл үүсгээгүй.
- [Функциональ матриц](FUNCTIONAL_DEVELOPMENT.mn.md) 17/30 = 56.7%, 13 хэсэгчилсэн; production 1/14 = 7.1%. Энэ засвар F06/D03-г бүхлээр хаахгүй. Дараагийн ээлж F24/P01 main 3D workspace том store layer, LOD ба source selection. Бодит төхөөрөмж/орд/sign-off/signing evidence шаардлагатай хэвээр.


## 2026-12-28 · F24/P01 үндсэн 3D-д дискэн блокийн bounded overlay

- Өглөөний PR [#38](https://github.com/ssboroo/Rainymine/pull/38) head `2209057`-ийн [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52199540416) амжилттай, өөр conflict/review үлдээгүй тул PR merge-ээр [main e88ac64](https://github.com/ssboroo/Rainymine/commit/e88ac64a2b74d95de3a0256aa55f473e0db35d46)-д нэгтгэв. [Post-merge Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52244344034) амжилттай.
- Дискэн сангийн тусдаа харагдацыг хадгалж, үндсэн scene-д нэг read-only snapshot нэмэх/арилгах цэс нэмэв. 100,000 хүртэл эх блок, glyph local origin + actor offset, эх ID/size/grade/NULL, боломжтой source bounds, camera fit. Main scene-ийн cell-picker, slab/cutaway/clip box-тай буруу утга холихгүй: overlay non-pickable, clipping идэвхтэй үед нуугдана, scene rebuild-д арилна. CRS/нэгж зөрсөн бол хуучин overlay хэвээр.
- [Шинэ таван regression](../tests/test_disk_workspace_overlay.py) 200,000 блоктой бодит synthetic SQLite, camera projection, UI entry (worker mock), read-only project/file hash, clearing/reload/CRS/clip. [Өмнөх зургаан disk preview regression](../tests/test_disk_preview_spatial.py) мөн тэнцсэн. Linux Python 3.12.16, VTK 9.3.1, Qt 6.8.3. [Дэлгэрэнгүй, 1 сая блокийн CPU benchmark](DISK_PREVIEW_3D.mn.md). Бодит GPU rendering хийгээгүй.
- Одоо байгаа `vtk==9.3.1` [GPU glyph mapper](https://vtk.org/doc/nightly/release/9.3/html/classvtkGlyph3DMapper.html), [BSD-3-Clause](https://github.com/Kitware/VTK/blob/v9.3.1/Copyright.txt); PyVista-ийн нэмэлт wrapper шаардлагагүй, dependency/security surface өсгөөгүй. CRS-д байгаа pyproj ашиглав. Лиценз, secret, dependency хувилбар өөрчлөөгүй.
- F24/P01 хэсэгчилсэн хэвээр, функциональ 17/30 = 56.7%, production 1/14 = 7.1%. Дараагийн үндсэн scene эх блок сонголт/measure ба хөдөлгөөний LOD. Бодит Windows/GPU, 10–50 сая блокийн interactive FPS/RAM, independent ордын баталгааг нэмж хүлээн авна.

 
## 2026-12-28 · F24/P01 үндсэн scene-ийн эх ID/төвийн хэмжилт

- PR [#39](https://github.com/ssboroo/Rainymine/pull/39) яг head 0cd4ac2-ийн [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52245209716) болон өмнөх main Windows CI тэнцсэн, conflict/review үлдээгүй тул [main d68bb21](https://github.com/ssboroo/Rainymine/commit/d68bb21f01a19e58cc814ae670e444562b74bb36)-д PR merge хийв. [Post-merge Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52299945628)-г тусад нь шалгана.
- Disk-only picking/measure mode, original ID/XYZ/size/grade/NULL, block highlight, two-centre 3D distance/ΔZ, camera near/far, no fallthrough/mixed ordinary measurement. Огтлол/cutaway/clip/scene rebuild-д pending хэмжилт арилна. Өгөгдөл/төслийн файл өөрчлөхгүй.
- [5 шинэ regression](../tests/test_disk_workspace_pick.py), 5 өмнөх overlay, 6 preview, нийт 16/16 локал тэнцсэн. 1 сая synthetic блокийн 99,452 түүвэр, 20/20 analytic source ID, 28.74 ms median / 52.39 ms p95; render/GPU FPS биш. [Дэлгэрэнгүй заавар ба хамаарал](DISK_PREVIEW_3D.mn.md). VTK 9.3.1 BSD-3-Clause, нэмэлт dependency/лицензийн өөрчлөлтгүй.
- F24/P01 бүрэн хаагдаагүй (LOD, clip, live refresh, physical Windows/GPU). Функциональ 17/30 = 56.7%, production 1/14 = 7.1%; 80%-иас давахад 8 бүрэн багц нэмж хэрэгтэй. 2027-01-23 зорилтын эрсдэл: D03-ийн физик диск/power-loss ба linked backup, P01-ийн physical performance, хараат бус бодит орд, signing зэрэг gate нээлттэй; одоогийн 16/16 локал үр дүнгээр хугацаанд 100% дуусна гэж батлахгүй.


## 2026-12-29 · F24/P01 үндсэн 3D camera LOD

- PR [#40](https://github.com/ssboroo/Rainymine/pull/40) exact head
  5f9a91d-ийн [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52301141994)
  ба [өмнөх main CI](https://github.com/ssboroo/Rainymine/actions/runs/52299945628)
  амжилттай, conflict/шийдээгүй review байхгүй тул
  [main 4c0bf72](https://github.com/ssboroo/Rainymine/commit/4c0bf7208d6c519ae0b94f0fe97e5bd2f27b7533)-д
  PR merge хийв. [Post-merge Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52421747441)
  шинэ ээлж эхлэхэд ажиллаж байсан; дахин шалгана. Draft #27 нэгтгээгүй.
- Үндсэн 3D read-only disk overlay-д VTK camera drag/release event, cached
  ≤25,000 motion glyph, амарсан үед full sample, source bounds ба
  HUD, mapper-тэй ижил ID/grade/size/XYZ picking нэмэв. Source болон project
  файл өөрчлөгдөхгүй. [5 шинэ LOD regression](../tests/test_disk_workspace_lod.py),
  10 өмнөх main overlay/pick, 6 preview = **21/21** локал тэнцсэн.
  1 сая synthetic SQLite: 99,452 → 25,000 (74.9% glyph reduction),
  GPU/FPS биш. [Дэлгэрэнгүй benchmark ба лиценз](DISK_PREVIEW_3D.mn.md).
- Одоо байгаа VTK 9.3.1 (BSD-3-Clause) дахин ашигласан, шинэ dependency,
  лицензийн өөрчлөлтгүй. F24/P01 хэсэгчилсэн, clip/live refresh ба физик
  Windows/GPU шалгалт үлдсэн. Функциональ 17/30 = 56.7%, production
  1/14 = 7.1%; хоёр босго тусдаа.
- **Долоо хоногийн зорилтын хяналт (12-23–12-29):** #32 recovery UI
  regression болон 50,000 блокийн synthetic save/load/history regression
  шийдсэн; зэрэг process-ийн recovery lock, snapshot хамгаалалт ажилласан.
  Харин D03-ийн бодит disk-full/power-loss болон .rmdb linked backup,
  P01-ийн 10–50 сая блок физик FPS/RAM/GPU, W01/R01 ба бодит ордын хараат бус
  acceptance нээлттэй. Эхний 7 хоногийн бүх production evidence бүрдээгүй,
  2027-01-23-д 100% амжих баталгаа байхгүй. Дараагийн ээлж F06 linked DB
  backup/recovery integrity, дараа нь F24 clipping/live refresh, F08/F09/F12
  болон уурхайн төлөвлөлтийн functional gap; Windows/GPU hardware,
  зөвшөөрөлтэй бодит dataset, qualified sign-off, owner signing/license-г
  эзэмшигчтэй зэрэг эхлүүлнэ.



## 2026-12-29 · #41 Windows CI гацалтын засвар

- Main 4c0bf72 [Windows CI 52421747441](https://github.com/ssboroo/Rainymine/actions/runs/52421747441)
  амжилттай. [#41 Windows CI 52422472545](https://github.com/ssboroo/Rainymine/actions/runs/52422472545)
  хоёр удаа ижил test дараалалд cancelled (3 LOD test OK, rotated
  test-д үр дүнгүй). Native VTK 9.3.1 random sampler-ийг өмнөх
  deterministic interval sampler + VTK point attribute copy-оор
  сольсон. [Шалтгааны сэжиг, эх сурвалж, benchmark](DISK_PREVIEW_3D.mn.md).
  VTK/NumPy pin, лиценз, secret өөрчлөхгүй.
- **23/23** локал regression, шинээр 2 тест: deterministic 16 удаагийн
  100k→25k sample, ID/size/grade/NULL, coordinate/vertex/ownership,
  edge budget. 1M synthetic, 50 sample build median 6.812 ms,
  p95 11.734 ms, quick_check OK. Windows шинэ head CI шаардлагатай.
- [#42 linked backup](https://github.com/ssboroo/Rainymine/pull/42)-ийн
  [Windows CI 52470468302](https://github.com/ssboroo/Rainymine/actions/runs/52470468302)
  амжилттай боловч #41-ийн дараа дарааллаар нэгтгэнэ; main ба PR head
  checks-ийг нэгтгэх бүрд дахин шалгана. Draft #27 хэвээр.
- F24/P01 ба F06/D03 partial; функциональ 17/30 = 56.7%, production
  1/14 = 7.1%, тоо өөрчлөгдөөгүй. Physical Windows/GPU, clip/live refresh,
  автомат .rmdb backup, бодит ордын хяналт, signing үлдсэн.

## 2026-12-31 · F24/P01 үндсэн 3D түүврийн агуулга

[№42](https://github.com/ssboroo/Rainymine/pull/42), [№43](https://github.com/ssboroo/Rainymine/pull/43)
нэгтгэгдэж [суурь main Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52878292843) тэнцсэн.
40,401 блоктой сангийн засварын дараа хуучин давхарга сонгогдох алдааг давтаж,
хадгалсны дараах шинэчлэлт нэмэв. [Тест](../tests/test_disk_workspace_refresh.py),
[10 сая блокийн хэмжилт ба заавар](DISK_PREVIEW_3D.mn.md). Локал 61/61 тест тэнцэв.
50,000 блоктой тусдаа offscreen туршилтаар Qt worker ашиглан NULL → 1.5 → NULL → 1.5
дарааллыг батлав. F24/P01 хэсэгчилсэн хэвээр. Функциональ 17/30, үйлдвэрлэлийн
баталгаа 1/14. Огтлол ба бодит Windows/GPU үнэлгээ хийгдээгүй.

## 2027-01-01 · F11/G02 хагарлын бүсийн хөндлөн шалгалт

[№44](https://github.com/ssboroo/Rainymine/pull/44) нэгтгэсний дараах
[main 75b034e Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52969820541)
тэнцсэн (эх код, багцад тус бүр 488 тест). Энэ нь засварын өмнөх суурь.

- Хоёр бүсийн 100, 10 ба 2, 2 гэсэн дөрвөн композит, дээд хязгаар 10.
  Өмнө нь хяналтын дундаж хоёр бүсийг хольж baseline RMSE 55.21272 гарсан.
  Одоо бүс тус бүр дотор ижил хязгаарласан утгатай учир baseline RMSE болон
  RMSE 0, анхны утгаар raw RMSE 45 хэвээр. [Хэрэглэх заавар](REVIEW_WORKFLOW.mn.md).
- Локал Linux, Python 3.12 дээр 41/41 тест, үүнд [6 шинэ шалгалт](../tests/test_cross_validation_zones.py)
  болон сэргээх цонхны тест багтсан. `python -m tests.test_cross_validation_zones`
  ажиллуулахад 10,000 зохиомол сорьц, 2 бүс, 1,000 цэгийн ordinary kriging
  шалгалтын 3 давталтын медиан 0.663 секунд. Энэ нь 3D блокийн хурдыг хэмжихгүй.
- [NumPy Developers 2.2.6](https://pypi.org/project/numpy/2.2.6/) (BSD-3-Clause,
  [лиценз](https://numpy.org/doc/stable/license.html)) ашиглан бүс ба цооногоор
  шүүсний дараа [дундаж](https://numpy.org/doc/2.2/reference/generated/numpy.mean.html)
  бодно. [LeaveOneGroupOut](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.LeaveOneGroupOut.html)
  зарчимтай тулгав. Шинэ сан, хуулсан код байхгүй. Түгээлтийн лицензийн хяналт хэвээр.
- F11-ийн хүрээ өөрчлөгдөөгүй. G02 хэсэгчилсэн, бодит ордын домэйн тус бүрийн
  жишиг ба хөндлөнгийн баталгаа үлдсэн. Функциональ 17/30, үйлдвэрлэлийн баталгаа 1/14.

### №45 Windows EXE шалгалт

[Эхний хоёр оролдлого](https://github.com/ssboroo/Rainymine/actions/runs/53104700231)
тус бүрд 494 Python тест тэнцсэн ч багцалсан EXE-ийн шалгалт 1 буцаасан.
Суурьтай харьцуулахад attrs 26.1.0 → 26.2.0 өөрчлөгдсөн. Windows-ийн
хоосон логоос Python traceback авах боломжгүй байв. Linux дээр PyInstaller
6.12.0, Fiona 1.10.1, jsonschema 4.23.0, attrs 26.2.0 ашиглаж жижиг
багцад Fiona импортлоход attr.validators олдохгүй байсныг давтав.
[Шинэ хувилбарын өөрчлөлт](https://www.attrs.org/en/stable/changelog.html)
дээр модулиудыг хэрэгтэй үед нь ачаалдаг болсон. PyInstaller-д
`--hidden-import attr.validators` нэмэхэд ижил жишээ тэнцэв.
[attrs 26.2.0](https://pypi.org/project/attrs/26.2.0/) нь өмнөх дам хамаарал.
Hynek Schlawack болон attrs contributors-ийн MIT лицензийг багцад
метадататай нь оруулна. [EXE шалгалт](../rainymine/packaged_checks.py)
GeoTIFF болон GeoPackage файлыг бодитоор уншиж шалгана.

## 2027-01-01 · F24/P01 дискэн давхаргын босоо зүсэлт

[№45](https://github.com/ssboroo/Rainymine/pull/45) нэгтгэсэн
[883fcad Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/53109029501)
494 тест, EXE, суулгагчийн шалгалтад тэнцэв. Энэ нь зүсэлтийн өөрчлөлтийн өмнөх суурь.

- [200,000 блокийн шалгалт](../tests/test_disk_workspace_overlay.py) дээр
  90°, шилжилт 0 м, зузаан 80 м үед түүврийн 8,848 блок огтлолцсон ч өмнө нь
  давхарга бүхэлдээ нуугдаж байв. Одоо тэдгээрийн зөвхөн огтлолцсон хэсэг харагдана.
- [Шинэ тест](../tests/test_disk_workspace_slab.py), [заавар ба хэмжилт](DISK_PREVIEW_3D.mn.md).
  Linux дээр диск, камер, сонголт, шинэчлэлт, сэргээх цонхны 44/44 шалгалт тэнцэв.
- Зохиомол SQLite тор 500 × 400 × 50, эх (500000,5300000,1000), хэмжээ (4,6,2) м.
  10 сая мөрөөс 99,680 түүвэр. Төслийн эхийг торын эхтэй ижил авч,
  90°/+1000 м ба 270°/−1000 м (800 м зузаан) үед 39,160 блок, хөдөлгөөнд 25,000.
  0°/+1200 м ба 180°/−1200 м (90 м зузаан) үед 3,360 блок. Mapper болон сонголтын
  ID таарч, эх сангийн SHA-256 өөрчлөгдөөгүй. Дэлгэцийн пиксел болон бодит GPU хэмжээгүй.
- F24/P01 хэсэгчилсэн хэвээр. Функциональ 17/30, үйлдвэрлэлийн баталгаа 1/14.
  Бодит Windows 10/11 дээр 10–50 сая блоктой туршилт, ташуу огтлол, хараат бус үнэлгээ үлдсэн.

## 2027-01-02 · F24/P01 том координаттай дискэн түүврийн огтлол

- [№46](https://github.com/ssboroo/Rainymine/pull/46) нэгтгэсэн `ac22345` дээр
  [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/53226123748) тэнцсэн.
  Хоосон төслийн Y шилжилт 5,301,494 м-ээс 100,000 м болж хязгаарлагдаж байв.
  GUI ба хадгалах шалгалт одоо ижил хязгаартай. [Хэрэглэх заавар](DISK_PREVIEW_3D.mn.md).
- Локал Linux, Qt offscreen, VTK render унтраасан орчинд 54 тест тэнцэв.
  [Шинэ тест](../tests/test_disk_section_focus.py) жижиг SQLite торын дөрвөн чиглэл,
  эх ID, камерын төв, файлын байт хэвээр үлдэх, .rmine дахин нээх, түүврийн завсар,
  ташуу чиглэл, cutaway болон хязгаарыг шалгав.
- [NumPy 2.2.6](https://pypi.org/project/numpy/2.2.6/) төслийн тогтоосон хувилбар,
  Windows x64 CPython 3.12 багцтай. [argmin](https://numpy.org/doc/stable/reference/generated/numpy.argmin.html)
  эхний хамгийн ойр мөрийг шугаман хайлтаар олно. Шинэ хамаарал, гаднын код нэмээгүй.
  [NumPy Developers, BSD-3-Clause](https://numpy.org/doc/2.2/license.html) мэдэгдэл,
  багцад орсон сангуудын лиценз, [шинэ хувилбар](https://github.com/numpy/numpy/releases)
  ба [аюулгүй байдлын мэдээлэл](https://github.com/numpy/numpy/security/advisories)-ийг
  түгээлтийн хувилбарт дахин шалгана.
- Функциональ 17/30, үйлдвэрлэлийн баталгаа 1/14 хэвээр. Ташуу огтлол, бодит
  10–50 сая блокийн Windows/GPU туршилт, хараат бус баталгаа үлдсэн.
