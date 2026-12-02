# Release Change Register

离线配置变更登记原型。运维员可读取某演练场实际应用的有效配置，也可预览一份提案对各配置项的改动。两条命令均只读本地 JSON。所带场地和配置都是自编的演示数据。

运行需 Python 3.10 或更新版本，仅用标准库。

```sh
python3 -m changebook examples/catalog.json show practice
python3 -m changebook examples/catalog.json preview examples/proposal.json
python3 -m changebook examples/catalog.json appeal examples/case.json --side school
python3 -m changebook examples/catalog.json appeal examples/case.json --side pupil
```

配置目录为每项记录负责方、类型和默认值。场地自己的覆盖值优先于默认值。提案给出目标场地和要改的值，预览列出当前值、拟变的值和负责方。输入引用不存在的配置项、场地或类型错误时拒绝。保存目录或预览不会触发对其它程序的调用。

## 申诉办理

`appeal` 在一份案件文件里跑完整个申诉流程。目录可另带 `records`，为每笔预约保存真正用于它的场地覆盖、当时绑定的号段和柜台实际返还的退单；这些值同样按配置项类型校验。

案件文件包含 `facts`、`slots` 和有序的 `operations`。要点：

* **定责席**（`regime.py`）把同一笔已见事实分别按签约旧规和实用新规办理。原先就缺借用资格、旧柜实际已空、或新旧规都同意却因柜锁故障退回，都不构成新配置夺走机会。柜台后补来的资格不倒填；原预约自带、日后才确认的豁免可以算数。
* **救济处**（`relief.py`）只对定责席确实核出的受影响权利建一次可刷开一次的补练约。适合该类柜的最后空档被别案占走时记为欠补，不能刷开别的柜。
* **见证与保管**（`evidence.py`）——学校只保一套制度。领用当刻封存的见证结果只能重演它看过的规则，领用后才出现、两边都没看过的豁免无法补演。退件授予的保管件在限期内存放，到期销毁；未授予保管的退件不留秘密附件。保管期内可按申诉当日获准的既有例外重新验。

`--side` 决定输出面向学校还是学员；两种视图都直接读同一份办理记录。运行 `python3 -m unittest discover -s tests` 可跑规则测试。
