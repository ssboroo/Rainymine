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
- Энэ нь түр read-only snapshot: үндсэн scene-ийн polygon cell-picker-д ID зохиож өгөхгүйн тулд non-pickable. Эхний хувилбарт эх ID сонгох, төв хооронд хэмжихдээ тусдаа disk preview ашиглаж байсан; үндсэн 3D-ийн шинэ горимыг доор тайлбарлав. Огтлол, cutaway, clipping box идэвхтэй үед overlay нуугдана, шалтгааныг viewport-д бичнэ. Түүврийн cutaway/section буюу live LOD биш. Project/scene rebuild-д overlay арилна; диск өөрчлөгдсөн бол дахин уншина. **Үндсэн 3D-ийн дискэн дүрс арилгах** командаар гар аргаар арилгана. Өгөгдлийн файл, төслийн undo/dirty state-д өөрчлөлт оруулахгүй.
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
