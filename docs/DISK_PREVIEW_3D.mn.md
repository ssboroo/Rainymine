# Дискэн блокийн бодит 3D харагдац · P01 / 2026-12-27

Суурь: main `63e8417`, PR №33. Энэ нь 3D харагдацын засвар болохоос
50 сая блокийг бүгдийг нь нэг кадрт дүрслэх баталгаа биш.

## Өмнөх доголдол ба шинэ хэрэглээ

- 500 × 500 × 200 (50,000,000) тогтмол торонд 100,000 блокийн
  түүвэр `id % 500 = 0` байх үед бүх сонголт X-ийн эхний хавтгайд
  багтаж, 3D биет нимгэн хавтгай шиг харагдана.
- Тогтмол торонд XYZ тэнхлэг тус бүрээр жигд байрлал сонгож,
  гадна давхаргуудыг хамруулна (төсвөөр бүх буланг хамруулах боломжтой үед).
  Энэ хэмжээний торонд 63 × 63 × 25 = 99,225 эх блок сонгогдоно.
  SQLite эх ID, XYZ, dx/dy/dz, grade, NULL утгыг өөрчлөхгүй.
- Тогтмол тор биш CSV импортод ID интервалын детерминистик түүвэр
  ашиглана. Бүрэн орон зайн хамрах хүрээг баталгаажуулсан гэж тэмдэглэхгүй.
  Бүх блок уншсан эсвэл XYZ түүвэр нь гадна давхаргуудыг хамарсан үед
  3D хүрээ нь эх загварын XYZ хязгаарыг харуулна; хүрээ нь блок биш.
- Блок санг `Блок сан холбох…`-оор сонгоход тусдаа эргүүлэх/томруулах
  3D харагдац нээнэ. Өмнө холбоотой санг харахдаа 3D цонхны
  `Дискэн блок 3D харах…` товч эсвэл ижил нэртэй цэсийг ашиглана.
  Гарчигт сангийн файл, эх/дүрсэлсэн блокийн тоо болон түүвэрлэлтийн
  аргыг харуулна. Саарал блок = агуулгагүй (NULL).
- Түүврийн бүх блокийг жинхэнэ хэмжээгээр GPU glyph болгон дүрслэнэ.
  Түүврийн харагдацын завсар нь бодит хоосон чулуулаг гэсэн утга биш.
  Эх блок сонгох, төв хооронд хэмжих боломж хэвээр.
  Хөдөлгөөнд ≤25,000 эх блокийн LOD; хөдөлгөөн зогсоход түүврийг сэргээнэ.
- Уншилт ба түүвэрлэлтийг нэг read transaction-д гүйцэтгэж,
  cancel үед уншилтыг зогсооно. Эх файлд өөрчлөлт бичихгүй.
  Бүтэн эх геометрийг RAM-д хуулж оруулахгүй (түүврийн дээд хязгаар 250,000).

## Автомат нотолгоо

```bash
python -m unittest discover -s tests -p "test_disk_preview_spatial.py" -v
```

Linux, Python 3.12.16, VTK 9.3.1, NumPy 2.3.5, SQLite 3.55.0,
pyproj 3.7.1, Qt/PySide6 Essentials 6.8.3: **6/6 тест тэнцсэн
(1.199 с)**.

- 50 сая ID-ийн томьёо: төсөв, давтагдах үр дүн, 3 тэнхлэг,
  эхний/сүүлийн блокийн ID. 50 сая мөртэй файлыг энэ тест үүсгээгүй.
- 200,000 блоктой бодитоор үүсгэсэн synthetic SQLite файл: XYZ,
  хэмжээ, grade 0, 1.25 болон NULL, эх ID, full bounds, quick_check.
  VTK glyph mapper-ийн бодит 3D bounds, non-pickable хүрээ,
  ray pick ба LOD-ийн эх индексийг шалгав.
- Thin/anisotropic grid, 1–2 блокийн төсөв, 1000 мөрийн
  бодит CSV импорт, cancel/reopen, гэмтсэн ID, Qt холбоход нээх
  урсгал (file dialog ба preview callback mock).

Өмнөх [50 сая блокийн дискэн benchmark](benchmarks/linked-strata-50m-linux.json)
нь уншилтын өмнөх нотолгоо; шинэ дүрслэлийн FPS болон RAM хэмжилт биш.
Орон нутгийн орчинд GPU/дэлгэцгүй тул пикселийн дүрслэл эсвэл Windows
10/11 дээр гар ажиллагаатай камерт туршаагүй. Үндсэн жижиг .rmine
block model-ийн хүснэгтэд 50 сая блок нэмээгүй, тусдаа .rmdb харагдац нь
түүвэр юм. P01, U01, W01 болон бодит ордын V01 бүрэн хаагдаагүй.
Шинэ Windows CI-г PR-ийн Checks хэсгээс шалгана.

## Хамаарал

Одоо байгаа `vtk==9.3.1` GPU [vtkGlyph3DMapper](https://vtk.org/doc/nightly/html/classvtkGlyph3DMapper.html)
ба `vtkMaskPoints` ашиглав; шинэ dependency, гуравдагч талын кодын
хуулбар, лицензийн өөрчлөлт байхгүй. VTK-ийн
[BSD-3-Clause лиценз](https://github.com/Kitware/VTK/blob/v9.3.1/Copyright.txt)
холбоосыг хадгалав. Түгээлтийн notice/security, бодит Windows GPU
нийцлийн эцсийн шалгалт хэвээр.


## 2026-12-28 · Үндсэн 3D workspace-ийн дискэн түүвэр

**Мэргэжлийн хэрэгсэл → Дискэн блок сан → Үндсэн 3D-д дискэн блок харуулах…** командыг сонгож, өмнө нь холбоотой .rmdb-г сонгоно. Уншилт cancellable worker-д; нэг удаад хамгийн ихдээ 100,000 эх блокийн snapshot үндсэн viewport-д гарна. Тусдаа 3D viewer болон .rmine-ийн жижиг блок хүснэгт өөрчлөгдөхгүй. Эх CRS/агуулгын нэгж төсөлтэй таарах ёстой. Өөр CRS/нэгжийг автоматаар хөрвүүлэхгүй.

- Цооног/mesh-ийн scene origin өөрчлөгдөхгүй. Glyph-ийн local float координат ба double actor offset ашиглаж дэлхийн координатад тааруулна. Харагдацын camera fit-д disk extent орно. Түүвэрлэлтийн төрөл, дүрсэлсэн/эх тоог viewport дээр үзүүлнэ; саарал = NULL. Бүтэн source bounds мэдэгдсэн тохиолдолд л outline харуулна.
- Энэ нь түр read-only snapshot: үндсэн scene-ийн polygon cell-picker-д ID зохиож өгөхгүйн тулд non-pickable. Эхний хувилбарт эх ID сонгох, төв хооронд хэмжихдээ тусдаа disk preview ашиглаж байсан; үндсэн 3D-ийн шинэ горимыг доор тайлбарлав. Огтлол, cutaway, clipping box идэвхтэй үед overlay нуугдана, шалтгааныг viewport-д бичнэ. Түүврийн cutaway/section биш; хөдөлгөөний LOD-ийг доор тайлбарлав. Project/scene rebuild-д overlay арилна; диск өөрчлөгдсөн бол дахин уншина. **Үндсэн 3D-ийн дискэн дүрс арилгах** командаар гар аргаар арилгана. Өгөгдлийн файл, төслийн undo/dirty state-д өөрчлөлт оруулахгүй.
- Linux, Python 3.12.16, VTK 9.3.1, PySide6 Essentials 6.8.3, pyproj 3.7.1: `test_disk_workspace_overlay.py` **5/5**, `test_disk_preview_spatial.py` **6/6**. Шинэ тест нь 200,000 мөрийн SQLite, эх ID/NULL, world coordinates, дөрвөн camera чиглэл өргөн/нарийн viewport, clipping, project/file hash, GUI command callback (worker mock), устгал ба солилтыг шалгана.
- Тусдаа synthetic 1,000,000 блокийн CPU хэмжилт (100×100×100, 5 м, Linux, render callback mock): 99,452 эх блокийн түүвэр; create 1.777 с; preview + SQLite quick_check 0.634 с; VTK overlay/camera pipeline 0.371 с; нийт process peak RSS 225.2 MiB; quick_check OK. Энэ нь бодит render, FPS, GPU эсвэл 10/50 сая блокийн баталгаа биш.
- [VTK 9.3 glyph mapper](https://vtk.org/doc/nightly/release/9.3/html/classvtkGlyph3DMapper.html) ашигласан, [BSD-3-Clause](https://github.com/Kitware/VTK/blob/v9.3.1/Copyright.txt). Одоо байгаа dependency-г дахин ашиглав, шинэ багц эсвэл гуравдагч талын код хуулж оруулаагүй. Windows CI болон бодит GPU/ордын хяналт үлдсэн.

 
## 2026-12-28 · Үндсэн 3D-д эх блок сонгох ба хоёр төв хэмжих

- **Мэргэжлийн хэрэгсэл → Дискэн блок сан → Үндсэн 3D-д дискэн блок сонгох**: харагдаж буй read-only түүвэрт сонгоно. Эх .rmdb ID, XYZ (метр), dx/dy/dz, grade ба нэгжийг HUD-д бичиж, тухайн блокийн хэмжээнд таарсан улбар шар хүрээ харуулна. Grade NULL ба 0 ялгаатай.
- **Дискэн блокийн төв хооронд хэмжих**: дараалан хоёр түүвэр блокийг сонгоход төвөөс төвийн бодит 3D зай, signed ΔZ, эх хоёр ID ба шугам гарна. Хоосон ray нь шинэ ID зохиохгүй; эхний цэгийг хадгална. Дахин ижил команд дарж гарах, ердийн Сонгох/Хэмжих команд сонгох, огтлол/cutaway/clip идэвхжих эсвэл snapshot дахин ачаалахад disk mode ба pending хэмжилт арилна.
- Зөвхөн disk snapshot-ийн ray: VTK display-to-world near/far гүнээр хязгаарлаж, scene origin нэмээд source oriented-box hit олно. Хамгийн ойрын түүвэр ID сонгоно; бусад scene mesh/цооногийн occlusion-аар шүүхгүй, бүтэн .rmdb-ийг pick хийхгүй. Ердийн polygon picker, in-memory хүснэгт, hover ба хэмжилттэй холихгүй. Сансрын/географик нэгж хөрвүүлэхгүй.
- 3×3×3 бодит synthetic SQLite тор, 3×4×12 м хэмжээ, original ID 0 ба 26: 3D зай 26 м, ΔZ +24/−24 м; ray max depth, parallel/perspective, NULL/0, highlight/line lifecycle, disk-only UI callback, эх файлын SHA256 болон project equality шалгасан. Linux Python 3.12.16, VTK 9.3.1; шинэ 5/5, өмнөх overlay 5/5, preview 6/6 буюу **16/16** regression тэнцсэн.
- 1 сая synthetic блок, 99,452 эх түүвэр, 20 projected pick: **20/20 зөв эх ID**, median 28.74 ms, p95 52.39 ms, process peak RSS 235.2 MiB. Зөвхөн CPU ray + selection geometry (render callback mock); бодит GPU FPS, hardware click, 10–50 сая source-ийн интерактив шалгалт биш.
- [VTK 9.3 vtkRenderer API](https://vtk.org/doc/nightly/release/9.3/html/classvtkRenderer.html), [VTK BSD-3-Clause](https://github.com/Kitware/VTK/blob/v9.3.1/Copyright.txt), өмнөх NumPy analytic ray кодыг дахин ашигласан. Шинэ dependency, хуулсан upstream код, лиценз/secret өөрчлөлтгүй. Дараагийн шат: хөдөлгөөний LOD, зөвхөн тухайн кадрын дүрслэгдсэн ID-г сонгох consistency, clip/live refresh, физик Windows/GPU acceptance.


## 2026-12-29 · Үндсэн 3D workspace-ийн хөдөлгөөний LOD

- Үндсэн 3D-ийн read-only .rmdb дүрс 25,000-аас олон түүвэр блоктой бол
  камерын бодит drag хөдөлгөөнд **≤25,000** эх блокийн дүрсэнд түр шилжинэ.
  Button press дангаараа LOD солихгүй (click сонголтыг эвдэхгүй).
  Drag release-д бүрэн түүвэр (≤100,000) сэргээнэ; жижиг түүвэр өөрчлөгдөхгүй.
  Эх source тоо, тухайн үеийн дүрслэгдсэн тоо, LOD төлөв HUD-д тусдаа харагдана.
  Discrete wheel zoom-д бүтэн түүвэр хэвээр.
- VTK mask-ийг snapshot үүсэхэд нэг удаа тооцно. Size, grade/NULL,
  orientation, original ID хэвээр; mapper ба ray hit нэг ижил ID дэд
  олонлог хэрэглэнэ. Тухайн LOD-д байхгүй блок дээр click хийвэл таарахгүй.
  Өмнө сонгосон эх ID-ийн highlight/measurement annotation болон хүлээж буй
  эхний төв camera navigation дунд хадгалагдана. Camera fit-д бүрэн түүврийн
  эсвэл source bounds өөрчлөгдөхгүй. Огтлол/нууцлах/clear үед LOD сэргээгдэж,
  interaction mode хуучин дүрэмтэй адил цэвэрлэгдэнэ.
- [5 шинэ LOD regression](../tests/test_disk_workspace_lod.py):
  160,000 synthetic SQLite блок, урвуу эрэмбэтэй source ID, actual VTK
  trackball style drag/release callback (OpenGL render хийгээгүй),
  mapper ID/grade/size/world coordinates, орхисон ID-г сонгохгүй байх,
  rotated glyph array, camera bounds, measurement anchor, hide/clear ба
  read-only SHA256/project equality. 15 workspace + 6 preview = 21/21 tests
  локал Linux дээр тэнцсэн. Python 3.12.16, VTK 9.3.1, PySide6 Essentials 6.8.3.
- 1,000,000 synthetic SQLite блокийн CPU microbenchmark: амарсан түүвэр
  99,452 → хөдөлгөөнд 25,000 (74.9% **цөөн glyph**, FPS-ийн өсөлт биш).
  Preview 0.551 с, overlay build 0.455 с, cached on/off pair median
  0.016 ms / p95 0.040 ms (100 pair, render/driver upload хийгээгүй);
  process peak RSS 237.2 MiB, SQLite quick_check OK. Энэ нь 10–50 сая
  блок, бодит GPU render, Windows төхөөрөмжийн FPS баталгаа биш.
- Одоо байгаа VTK 9.3.1-ийн [vtkMaskPoints](https://vtk.org/doc/nightly/html/classvtkMaskPoints.html)
  болон vtkInteractorStyleTrackballCamera API ашигласан; VTK
  [BSD-3-Clause](https://github.com/Kitware/VTK/blob/v9.3.1/Copyright.txt).
  Шинэ dependency эсвэл upstream code хуулсангүй. Төслийн dependency/лиценз
  хувилбар өөрчлөхгүй; бүх түгээлтийн security/license аудит W01-д үлдсэн.



## 2026-12-29 · Windows LOD гацалтын засвар (#41)

- Ижил head 9abe964-ийн [Windows CI attempt 1](https://github.com/ssboroo/Rainymine/actions/runs/52422472545/attempts/1)
  болон [attempt 2](https://github.com/ssboroo/Rainymine/actions/runs/52422472545/attempts/2)
  хоёулаа 45 минутын хязгаарт cancelled. Хоёуланд нь эхний 3 LOD тест OK,
  дараагийн rotated glyph test-ийн үр дүн гараагүй. Энэ нь skip/pass биш.
- VTK 9.3.1-ийн [vtkMaskPoints.cxx](https://github.com/Kitware/VTK/blob/v9.3.1/Filters/Core/vtkMaskPoints.cxx)
  RANDOM_SAMPLING нь C rand()-аас 0 авч болох утгад log() хэрэглэж,
  нөхцөлт давталт хийдэг. [MSVC rand()](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/rand)
  RAND_MAX=32767 тул edge case боломж өндөр. Энэ нь эх код ба хоёр
  давтагдсан CI гацалтад тулгуурласан **сэжиг**, Windows stack trace-аар
  яг шалтгааныг нотлоогүй.
- Хоёр 3D viewer-ийн shared LOD-аас native random filter-ийг бүрэн
  хасаж, Rainymine-ийн өмнөх NumPy interval sampler-ийг дахин ашиглав.
  Disjoint interval тус бүрээс нэг эх мөр; яг min(budget,count) ширхэг,
  deterministic, давхардалгүй; rejection loop байхгүй. VTK CopyData-аар
  source ID (IdType), local coordinate, хэмжээ, scalar/NULL, orientation
  array, vertex topology-г нэг ижил мөрөөс бие даасан polydata-д хуулна.
  Камерын bounds, сонголт/хэмжилт, эх файлд өөрчлөлт орохгүй.
  Энэ нь display sample болохоос нөөцийн статистикийн түүвэр биш.
- Өмнөх 5 LOD тестийг хэвээр ажиллуулж, 2 regression нэмсэн.
  100,000 мөр → 25,000, 16 давталтад яг ижил ID/array; native random
  filter дуудахыг test mock хориглосон. Empty/small/full/tiny budget,
  point cloud vertex, эх өгөгдлөөс бие даасан хуулбар шалгасан.
  Test setup-д 90 с Python stack dump оношлогоо (timeout-ыг өсгөхгүй,
  skip хийхгүй). 17 workspace + 6 spatial preview = **23/23** Linux
  Python 3.12.16 / NumPy 2.3.5 / VTK 9.3.1 дээр тэнцсэн.
- 1 сая synthetic SQLite, 99,452 input → 25,000 LOD, 50 давталт
  deterministic; sample build median 6.812 ms, p95 11.734 ms,
  process peak RSS 253.4 MiB, SQLite quick_check OK. Энэ бол CPU
  copy benchmark; GPU FPS/Windows physical 10–50M acceptance биш.
- VTK 9.3.1 BSD-3-Clause, NumPy [BSD-3-Clause](https://github.com/numpy/numpy/blob/v2.2.6/LICENSE.txt),
  одоо байгаа pin өөрчлөгдөөгүй, шинэ dependency эсвэл upstream code
  хуулсангүй. Шинэ head дээр Windows CI дахин ажиллуулна;
  амжилттай болтол PR нэгтгэхгүй.

## 2026-12-30 · Тусдаа 3D цонхонд харагдах блокийг сонгох

[№41](https://github.com/ssboroo/Rainymine/pull/41) нь [Windows CI](https://github.com/ssboroo/Rainymine/actions/runs/52527062579)-д тэнцэж
[main-д орсон](https://github.com/ssboroo/Rainymine/commit/e5e66a6cc7cd802f001bb5cddaa99077077ed70a).
[Нэгтгэлийн дараах шалгалт](https://github.com/ssboroo/Rainymine/actions/runs/52651248386)-ыг тусад нь хянана.

1. Тусдаа блокийн 3D цонхонд хөдөлгөөний LOD болон хоёр төвийн хэмжилтийг асаана.
2. Эхний блокийг сонгоно. Камер хөдөлгөх үед хамгийн ойрын блокийг тухайн үед дүрсэлсэн мөрүүдээс хайна. Камерын ойр, хол хоёр хавтгайн гаднах блок сонгогдохгүй.
3. Хоосон зайд дарахад эхний төвийг хадгална. Дараагийн блокийн эх ID, агуулга, хоёр төвийн 3D зай, тэмдэгтэй ΔZ гарна. Зогсох эсвэл LOD унтраахад анхны түүврээс сонгоно.

[Регресс ба хэмжилт](../tests/test_disk_preview_pick.py) нь 50,001 мөртэй синтетик түүвэр, 64 битийн ID, давхцаж харагдах хоёр блок ашиглана.
Өмнө нь хөдөлгөөнд хасагдсан урд блокийг давтан сонгож 0 м гарсан. Засварын дараа арын блокийн ID 34359788368, агуулга 6.25, зай 8 м, ΔZ −8 м гарна. Параллель ба перспектив камерын холын хязгаараас цааш дарахад хэмжилт дуусахгүй.

Linux, Python 3.12.16, Qt offscreen (PySide6 6.8.3), VTK 9.3.1, NumPy 2.2.6 дээрх 4 хуучин болон 1 шинэ модулийн 25/25 тест тэнцэв. Доорх командуудыг төслийн үндсэн хавтсаас ажиллуулна.

```sh
python -m unittest discover -s tests -p "test_disk_preview_*.py"
python -m unittest discover -s tests -p "test_disk_workspace_*.py"
python -c "import sys; sys.path.insert(0, 'tests'); from test_disk_preview_pick import benchmark_clicks; benchmark_clicks()"
```

Нэг удаа халаасны дараах 21 сонголтын медиан хугацаа 50,001 мөр дээр 8.72 мс, 25,000 мөр дээр 3.87 мс байв. Qt callback, VTK координатын хувиргалт, CPU огтлолцол орсон. OpenGL зураглал болон хулганын үйлдлийг орлуулсан. Бодит Windows/GPU дээрх 10–50 сая блокийн FPS, RAM, огтлол ба өгөгдөл шинэчлэлтийн шалгалт үлдсэн. F24/P01 хэсэгчилсэн хэвээр.

[VTK DisplayToWorld](https://vtk.org/doc/nightly/html/classvtkViewport.html) ба төслийн одоогийн хайрцагтай огтлолцох тооцоог дахин ашиглав.
[VTK 9.3.1](https://pypi.org/project/vtk/9.3.1/) нь Windows x64 CPython 3.12 багцтай.
[BSD-3-Clause](https://vtk.org/about/#license) лицензийн мэдэгдэл, нөхцөл, баталгааны татгалзлыг түгээлтэд хадгална.
[VTK 9.7.3](https://vtk.org/download/) гарсан ч энэ засварт хувилбар, хамаарал, файл уншигч өөрчлөөгүй. Шинэ хувилбарын аюулгүй байдал, багцлалт, GPU нийцлийг тусад нь шалгана.

## 2026-12-31 · №43 — 3D тестийн дараа ЭБМЗ тайлан экспортлох

[Windows 52652071733](https://github.com/ssboroo/Rainymine/actions/runs/52652071733/job/162939516770)
дээр 3D сонголтын хоёр тест тэнцсэн ч дараагийн `test_one_click_runs_real_export_in_background`
дээр процесс код 1-ээр зогссон. Windows логт native stack байгаагүй.
Linux offscreen дээр тайлангийн тест дангаар тэнцсэн. Харин хуучин хоёр тестийн араас
ажиллуулахад Qt event loop руу ороход процесс унасан (SIGSEGV, 139).
`close()`-ийн дараа эцэг цонх, диалог, шошго гурвуул хүчинтэй үлдэж байсныг шалгав.

[Тестийн цэвэрлэгээ](../tests/test_disk_preview_pick.py) нь диалог, дараа нь эцэг цонхны
зөвхөн өөрийнх нь DeferredDelete үйл явдлыг GUI thread дээр гүйцэтгэж, native объект
устсаныг шалгана. Бусад цонхны event, timer-ийг ажиллуулахгүй.
[Тайлангийн бодит экспорт](../tests/test_ebmz_report.py), түүний шалгалт өөрчлөгдөөгүй.

Төслийн үндсэн хавтсаас хоёр тестийн багцыг нэг процесс дотор ажиллуулна.

```sh
python -X faulthandler -m unittest -v tests.test_disk_preview_pick tests.test_ebmz_report.ReportTests.test_one_click_runs_real_export_in_background
```

- №42 орсон [main](https://github.com/ssboroo/Rainymine/commit/56b1e9e82cc40313557a717672bd15b38b24e620) дээр №43-тай хамт Linux offscreen орчинд дээрх дараалал таван удаа дараалан тэнцэв. Дискэн харагдацын 25, тайлангийн 8, нөөцийн 6 тест нийт 39/39 тэнцсэн.
- Дээрх benchmark-ийг давтахад 50,001 ба 25,000 мөрийн медиан 6.19 ба 2.96 мс. Физик Windows/GPU-ийн хэмжилт болон №43-ын шинэ Windows CI тусдаа шаардлагатай.
- [Qt-ийн объектын амьдралын мөчлөг](https://doc.qt.io/qt-6/qobject.html#deleteLater), [sendPostedEvents](https://doc.qt.io/qt-6/qcoreapplication.html#sendPostedEvents) ашиглав. Тестийн isValid нь PySide6-Essentials 6.8.3-ын тогтоосон [Shiboken6 6.8.3](https://pypi.org/project/shiboken6/6.8.3/) хамааралд бий (The Qt Company, LGPL-3.0-only эсвэл GPL-2.0-only эсвэл GPL-3.0-only). Шинэ сан, түгээлтийн файл болон лицензийн өөрчлөлт байхгүй.

## 2026-12-31 · Засварын дараа үндсэн 3D давхаргыг шинэчлэх

**Мэргэжлийн хэрэгсэл → Дискэн блок сан → Үндсэн 3D-д дискэн блок харуулах…**
командаар холбосон сангаа сонгоно. Ижил сангийн блокийг засаж хадгалах, дискэн
өөрчлөлт буцаах эсвэл сэргээхэд хуучин давхарга, сонголт, дуусаагүй хэмжилт
арилна. Шинэ түүвэр гарсны дараа сонгох буюу хэмжих горимоо дахин асаана.
Камерын байрлал, томруулалт хэвээр байна. Давхаргыг шинэчлэхэд одоогийн зүсэлтийн нөхцөлийг дахин хэрэглэнэ.

- Шинэчлэлт нь хадгалсан засварын дараах тусдаа уншилт. Шинэчлэлтийг цуцлах,
  уншихад алдаа гарах үед засвар дискэнд үлдэнэ. Хуучин утгыг харуулахгүй.
  Дээрх командаар дахин нээж болно. Засварыг буцаахдаа дискэн Undo ашиглана.
- Өөр замтай ижил нэрийн сан, алдаатай засвар, хоосон түүх нь одоогийн
  давхаргыг солихгүй. Тусдаа 3D цонх, гаднын программын өөрчлөлт болон
  геометр солигдсон санг гараар дахин нээнэ. Түүвэрт ороогүй блок нэмэгдэхгүй.
- [Уншигч](../rainymine/disk_model.py) нь зөвхөн унших холболтоор нэг
  [SQLite transaction](https://sqlite.org/isolation.html) дотор хамгийн ихдээ
  100,000 [эх ID](https://sqlite.org/queryplanner.html)-г 900 хүртэлх багцаар
  шалгана. Координат, хэмжээ, ID зөрвөл шинэ давхарга үүсэхгүй. Бүх сангийн
  NULL тоог дахин тооцохгүй тул хуучин тоог шинэ түүвэрт дамжуулахгүй.
  [SQLite](https://sqlite.org/copyright.html) нь public domain.
  [VTK 9.3.1](https://pypi.org/project/vtk/9.3.1/) нь [BSD-3-Clause](https://vtk.org/about/#license).
  Хамаарал, лиценз өөрчлөгдөөгүй.

### Давтах шалгалт

```sh
python -m unittest discover -s tests -p "test_disk_workspace_refresh.py" -v
python -c "import sys; sys.path.insert(0, 'tests'); from test_disk_workspace_refresh import benchmark_refresh; benchmark_refresh((500,200,100))"
```

[Долоон тест](../tests/test_disk_workspace_refresh.py) нь бодит SQLite файл,
VTK mapper, программын засварлах команд ашиглана. Дүрслэл болон ажлын дарааллыг
тестэд орлуулсан. WAL зэрэг бичилт, NULL ба тэг, сонголт ба хөдөлгөөний LOD,
ижил нэртэй өөр сан, цуцлалт, устсан файл, давхарга солигдох ба геометрийн
зөрүүг шалгана.

Linux, Python 3.12.16, SQLite 3.55.0, NumPy 2.2.6, түр санах ойн файл дээрх
синтетик нэгжийн туршилт. Сан нээлттэй үед халаасны дараах таван уншилтын медиан.

| Эх блок | Түүвэр | Түүвэр шинээр үүсгэх | Агуулга шинэчлэх |
|---:|---:|---:|---:|
| 1,000,000 | 99,452 | 380.75 мс | 252.19 мс |
| 10,000,000 | 99,330 | 1,099.71 мс | 195.76 мс |

Хоёр аргын эх ID, XYZ, хэмжээ, агуулга ижил. Файл нээх, VTK дүрслэл, GPU,
камер хөдөлгөх хугацаа ороогүй. Windows төхөөрөмжийн бодит ордын шалгалт үлдсэн.

## Үндсэн цонхны босоо зүсэлт · 2027-01-01

1. Ижил метрийн CRS, агуулгын нэгжтэй төслөө нээж, дискэн блокийн түүврийг үндсэн 3D цонхонд харуулна.
2. Зүсэлтийг идэвхжүүлж нормалын азимутыг 90° (+X), 270° (−X), 0° (+Y) эсвэл 180° (−Y) болгоно. Шилжилт нь үндсэн scene-ийн эхээс нормалын дагуу метрээр өгөгдөнө. Хоосон төсөлд эх нь (0, 0, 0). Хол байрласан түүвэрт доорх товчийг ашиглаж болно.
3. Зузааныг метрээр оруулна. Түүвэр блокийн зөвхөн зүсэлттэй давхацсан хэсгийг зурна. Зөвхөн зах нийлсэн блок харагдахгүй. Түүвэрт таарсан блок байхгүй бол давхарга нуугдана. Тухайн орон зайд эх өгөгдөл байхгүй гэсэн үг биш.
4. Дискэн блок сонгох буюу төв хооронд хэмжих горимыг асаана. Улбар хүрээ нь харагдаж буй хэсэг, ID, XYZ, хэмжээ, агуулга нь эх блокийн мэдээлэл. Зай, ΔZ болон шугам нь эх төвүүдийг ашиглах тул шугам зүсэлтээс гарч болно. Зүсэлт өөрчлөхөд хүлээгдэж буй эхний цэг болон сонголт арилна.
5. Зүсэлтийг унтраахад анхны түүвэр сэргэнэ. Дэлгэцийн түүврийг камераар хөдөлгөх үед зүсэлт дотроос 25,000 хүртэл блок сонгоно. Огтлолыг солиход санг дахин уншихгүй.

Өмнөх бүх зүсэлтэд давхаргыг нуух хязгаарлалт дээрх дөрвөн чиглэлд өөрчлөгдсөн.
Ташуу зүсэлт, эргэсэн тор, cutaway, clipping box үед давхаргыг нуусан хэвээр.
Энэ нь 100,000 хүртэл блокийн дүрслэл. Огтлолын эзлэхүүн, нөөц тооцох зориулалтгүй.

[Тест ба хэмжилт](../tests/test_disk_workspace_slab.py) — `python -m tests.test_disk_workspace_slab`.
Linux, Python 3.12, VTK 9.3.1, NumPy 2.2.6 дээр 100,000 түүврээс 50,000 блокийн
зүсэлт ба 25,000 блокийн хөдөлгөөний өгөгдөл бэлтгэхэд нэг халаалтын дараах
21 удаагийн медиан 11.08 мс. Дэлгэцийн render, FPS болон файл унших хугацаа ороогүй.
[Kitware VTK](https://vtk.org/about/) (BSD-3-Clause) сангийн
[vtkGlyph3DMapper](https://vtk.org/doc/nightly/html/classvtkGlyph3DMapper.html)
хэмжээсийн массивыг ашиглав. Хувилбарууд [тогтмол](../requirements.txt), шинэ хамааралгүй.

### Хоосон төсөлд хол байрласан түүврийг огтлох · 2027-01-02

1. Төсөлдөө метрийн CRS, нэгжээ тааруулж .rmdb түүврийг үндсэн 3D-д харуулна.
   Жишээ төслөөс **Тасалж харах** идэвхтэй үлдсэн бол унтраана. Clipping box мөн идэвхгүй байна.
2. **Огтлол** табаас дөрвөн үндсэн чиглэлийн аль нэг болон зузаанаа сонгоно.
   Давхарга нуугдсан ч **Түүврийн төвөөр огтлох** товчийг дарж болно.
   Камер огтлол руу харна. Шилжилтийг гараар засаж болно.
3. Товч нь анхны түүврийн захын нүүрнүүдийн дундаж байрлалд хамгийн ойр
   блокийн төвийг сонгосон тэнхлэгээр олно. Ижил зайтай бол эхний мөрийг авна.
   Жишээ нь Y = 5,300,009 м, төслийн эх Y = 0 үед 0° чиглэлд +5,300,009 м,
   180° чиглэлд −5,300,009 м болно. Түүврийн төв нь нийт ордын төвөөс зөрж болно.
4. Нэр өгч хадгалсан огтлолыг тухайн төслийн ижил 3D эхтэй үед дахин ашиглана.
   Төслийг нээхэд дискэн түүврийг дахин харуулна. Шилжилтийн шинэ хязгаар ±2,000,000,000 м.
   Хуучин хувилбар ±100,000 м-ээс хэтэрсэн огтлолтой төслийг нээхгүй тул
   хуучин хувилбартай хуваалцахдаа эх төслөө тусад нь хадгална.

[Тест ба хэмжилт](../tests/test_disk_section_focus.py) ажиллуулах команд
`python -m tests.test_disk_section_focus`. Linux, Python 3.12, 100,000 хиймэл блок,
нэг халаалтын дараах 21 хэмжилтийн медиан 0.79 мс. Зөвхөн шилжилт олох хугацаа.
Файл унших, VTK огтлох, GPU дүрслэл болон FPS ороогүй.
