# CAD / фотограмметрийн гадаад сангийн үнэлгээ — 2026-12-27

Зорилго: дрон зураг → хэмжилттэй 3D геометр, CAD зураг → метрийн project geometry. Rainymine-ийн хаалттай арилжааны түгээлтийн зорилго, одоогийн лиценз, нууц түлхүүрийг өөрчлөхгүй.

## Судалсан төслүүд

| Төсөл | Техникийн боломж | Лиценз ба шийдвэр |
|---|---|---|
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05) | Зураг бүрийн камер, гүн, point cloud сэргээх. [API](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/docs/api.md) нь first-view frame, arbitrary scale гэдгийг тодорхойлдог. PyTorch/accelerator болон checkpoint шаарддаг; CPU/GPU backend нь төхөөрөмжөөс хамаарна. | [FAIR Noncommercial Research License](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/LICENSE) §1.b.i нь судалгааны материал **болон үр дүнг** арилжааны хэрэглээнд хориглодог. Код, weight, output-ыг Rainymine-ийн арилжааны урсгалд оруулаагүй; тусгай бичгээр зөвшөөрөлгүй интеграц хийхгүй. |
| [Maiyulao CAD](https://github.com/daugf2527/maiyulao-cad/tree/0a7a24e732be52e94f419c047f828a9816c5131f) | Эх README-д DWG/DXF унших, хэмжих, зураг боловсруулах, command-line/MCP, Windows зэрэг платформууд дурдсан. Уурхайн бодит CAD эталон дээр эдгээр мэдэгдлийг шалгаагүй. | [AGPL-3.0-only](https://github.com/daugf2527/maiyulao-cad/blob/0a7a24e732be52e94f419c047f828a9816c5131f/LICENSE). Арилжааны ашиглалт өөрөө хориотой биш; хосолсон түгээлтэд эх кодын copyleft үүрэг үүсэх эрсдэлтэй. Эзэмшигчийн лицензийг өөрчлөхгүй тул код/сан/бинарийг нийлүүлээгүй, тусдаа лицензийн зөвшөөрөл эсвэл нийцлийн хяналт шаардлагатай. |
| [ezdxf 1.4.2](https://github.com/mozman/ezdxf/tree/v1.4.2) | Rainymine-д аль хэдийн pinned dependency. DXF modelspace-ийн уртын нэгж болон OCS→WCS хөрвүүлэлт хийх API-тай. | [MIT](https://github.com/mozman/ezdxf/blob/v1.4.2/LICENSE); одоо байгаа сангийн API-г хэрэглэсэн, шинэ dependency/лиценз оруулаагүй. License notice-г түгээлтийн R01 шалгалтаар баталгаажуулна. |
| [COLMAP](https://github.com/colmap/colmap/tree/61bdabe4a2bec20f19b7b9b6b2cf5102f13ba4e8) | Илүү тохиромжтой SfM/MVS судалгааны дараагийн нэр дэвшигч: Windows build, sparse/dense PLY гаргалт, camera reference-ээр geo-registration. | [BSD үндсэн сан](https://github.com/colmap/colmap/blob/main/doc/license.rst); third-party болон build dependency нь өөр лицензтэй тул түгээлтийн өмнө аудит шаардлагатай. Энэ удаа татаж, ажиллуулж эсвэл нэгтгээгүй. |

Upstream-ийн сүүлийн commit/баримт, лицензийг 2026-12-27-нд шалгав. Лицензийн зөвшөөрөл нь алгоритмын нарийвчлал, dependency security эсвэл Windows-ийн бодит баталгааг орлохгүй. Хоригтой төслөөс хэрэгжүүлэлтийн код хуулсангүй.

## Хэрэгжүүлсэн: DXF/DWG инженерийн хэмжээсийн хамгаалалт

Өмнө нь мм, см эсвэл фут зарласан DXF координатыг шууд метр гэж ойлгож, 2D POLYLINE-ийн elevation/extrusion-ийг алдаж байв. Жишээ: 3,000 мм шугам 3,000 м болох эрсдэлтэй байсан. Одоо:

- `$INSUNITS`-ээр modelspace LINE, LWPOLYLINE, POLYLINE, 3DFACE-ийн X/Y/Z-г project metres рүү хөрвүүлнэ. 2D POLYLINE-ийн WCS, elevation-ийг ezdxf-ээр бодит координатад шилжүүлнэ.
- Нэгжгүй/байхгүй header (R12 багтана) үед өөрөө метр гэж таамаглахгүй. DXF импорт болон тусдаа суулгасан ODA DWG→DXF adapter-ийн dialog-оос эх нэгжийг сонгоно. File units сонгосон бол нэгжгүй файл дээр тодорхой алдаа гарна. Fallback нь зарласан нэгжийг дарж өөрчлөхгүй. ezdxf 1.4.2-д хувиргалтгүй нэгжийг (жишээ нь US survey foot code 21) ил тод татгалзана; эх програмаас зөв метрийн экспорт гаргана.
- Нуман, curve-fit, spline legacy POLYLINE-ийг шулуун болгож чимээгүй орлуулахгүй. Одоо байгаа бусад unsupported entity-ийн тооллого хэвээр.
- Эх файлыг өөрчлөхгүй, DXF export-ийн metre header хэвээр. CRS, local origin, datum/vertical reference-ийг **автоматаар тогтоохгүй**; эх зураг төслийн яг ижил систем/эхлэлтэй эсэхийг импортын өмнө шалгана. INSERT/block, dimension, arc, native DWG зэрэг бүх entity-г энэ засвар хэрэгжүүлээгүй.
- [DXF units](https://ezdxf.readthedocs.io/en/stable/concepts/units.html), [POLYLINE](https://ezdxf.readthedocs.io/en/stable/dxfentities/polyline.html)-ийн API-тай тулгаж, яг pinned 1.4.2 дээр туршсан. 

```bash
python -m unittest discover -s tests -p test_dxf_units.py -v
```

9 шинэ автомат тест: өмнөх код дээр 11 failure (subtest орсон), 1 API error; зассан код дээр бүгд тэнцсэн. 3,000 × 2,000 мм polygon = 6 м², 5,000 шугамын synthetic DXF дээр 5,001 geometry-ийн бүх XYZ ба тоог шалгав. Linux x86_64 Python 3.12.16, ezdxf 1.4.2 шинэ 9 тест 1.643 с (fixture үүсгэлт, уншилт, шалгалт нийлсэн хугацаа); хуучин GeometryExchange 6, Core 18 тест тэнцсэн. Нийт 33. UI файлууд compile тэнцсэн; бүтэн Qt dialog, бодит ODA DWG файл болон Windows CI-г энэ локал орчинд шалгаагүй.

## Дроны зураг сэргээх дараагийн аюулгүй хөгжүүлэлт

1. Зөвшөөрөлтэй дрон зураг, camera metadata, RTK/GCP ба тусдаа check point; тодорхой projected CRS, метр ба өндрийн систем.
2. [COLMAP SfM/MVS](https://colmap.github.io/tutorial.html) туршилт; [geo-registration](https://colmap.github.io/faq.html#geo-registration) болон dense cloud-д ижил frame/scale хэрэглэх. Ямар ч arbitrary-scale XYZ-г уурхайн хэмжилт гэж ашиглахгүй.
3. Зөв georeferenced LAS/LAZ болгон экспортлох, CRS болон independent residual тайлангаа хадгалах. Rainymine-ийн одоогийн LAS/LAZ preview ба шүүлтийг ашиглаж болно. PLY→LAS georeference adapter, control-point matrix, зураг сэргээх автомат workflow нь **хараахан хэрэгжээгүй**.
4. Хяналтын цэгүүдийн XYZ RMSE, хамгийн их зөрүү, тасарсан хэсэг, ground/non-ground ангилал, эзлэхүүний жишиг, RAM/хугацаа/Windows GPU; уурхайн геодезистийн урьдчилан тохирсон хүлцэл ба гарын үсэгтэй баталгаажуулалт. Код/weight/third-party лицензийн жагсаалтыг түгээлтийн өмнө шалгана.

C01, D02, V01, W01 бүрэн хаагдаагүй. Энэ бол геометрийн өгөгдөл солилцооны жижиг, шалгаж болох засвар болохоос фотограмметр эсвэл бүх DWG бүтээгдэхүүнийг орлосон хувилбар биш.
