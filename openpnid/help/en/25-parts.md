---
title: Parts catalog
summary: The catalog of the components you buy again and again — valves, motors, instruments — kept outside the projects, as a tree of groups and parts that inherit their data; suppliers, fields of your own, spares, prices.
group: Building the project
---

A skid builder buys the same valves, motors and instruments project after project. The **parts catalog** keeps them once, with their data, codes, suppliers and prices, **outside the projects**: in a folder of your library that every project can use. An object of a project can come from the catalog and is born complete; the tag is still given by the database, as always.

A catalog is a **tree**. A **group** is not bought: it holds what the parts under it have in common (class, attributes, maker, suppliers, your own fields). A **part** is the code you order (a ball valve DN 25 of one series): it writes only what is its own and **inherits** everything else, field by field. A **spare** is bought too (a seal kit), has no tag and is never drawn: a part, or a whole group, lists its spares with the quantity per installed piece.

::: quick
**Do this**

1. **Make a catalog.** Tab **Parts** › **New catalog** (a code such as `ACME`, a name, the currency), or `openpnid parts new-catalog code=ACME`. It goes into the parts folder of OpenPnID; another folder (a shared drive) is added in **Settings › Program › Parts catalogs**.
2. **Register the suppliers** (page **Suppliers**): a code and a name each.
3. **Build the tree from the classes**: **Start from the class tree** with a class (HV) makes the groups *Valves › Manual and check valves › HV*. Under the class group, make a group per series (*Ball valves 3-piece SS316 PN40*) and write there what the whole series shares: valve type, rating, body material, maker, the suppliers.
4. **Add the parts** of the series: **New part**, only the size and the order code; then **Duplicate as…** for the next size.
5. Add your own **fields** (warranty, storage place) on the page **Fields** when you need them.
6. **Use it in a project**: **+ New from the catalog…** in the items of an equipment, **From catalog…** in the form of an object, or **Match the project…** for all of them at once. A finished project fills the catalog the other way: **From the project…**.
:::

## Groups, parts and inheritance

Every field of a part is read from the **nearest level that writes it**: the part itself, then its group, then the group above, up to the top. The page of a part shows, for every field, **where it comes from** — *written here* or *from: Ball valves 3-piece SS316 PN40* — and lets you write it here (an override for this part only) or take it away again (the value is inherited again).

| What | How it is inherited |
|---|---|
| description, maker, model, behaviour, components, unit of purchase, notes, documents, price, currency, price date | the nearest level that writes it |
| attributes, fields of the user | key by key: a part can override one attribute and inherit the others |
| supplier rows, spares | row by row (by supplier, by spare): a part adds or overrides a row, keeps the others |
| class | fixed by the **first** group that writes it: nothing under it can be of another class |
| code, name, stock code | never inherited: each entry has its own |

::: detail
- **Changing a group changes every part under it.** Before you save, the page says how many parts that is. Projects that use those parts see it in their Check (the part changed since it was copied).
- **Obsolete** marks an entry — a whole branch when it is a group — as not to be used any more: it stays in the catalog and in the projects that have it, and it is no longer proposed.
- **Delete** sends an entry to the **trash of the catalog**, from where it can be restored. A group with entries under it is not deleted (delete them first, or make the branch obsolete); a spare that a part lists neither.
:::

## Codes

The catalog gives the codes and never changes them: `<CLASS>-<NNNN>` for a part (`HV-0001`), `SP-<NNNN>` for a spare, `G-<NNNN>` for a group. A code that went to the trash is not given again. The **stock code** of your warehouse is a field of its own, optional, unique in the catalog when it is written.

## Suppliers

A part can be bought from several suppliers and a supplier sells many parts. The **register** (page **Suppliers**) holds each supplier once: code, name, contact, e-mail, phone, website, currency, notes. A part — or a group, for every part under it — has one **supplier row** per supplier: the supplier's own code for the part, the **minimum order quantity**, the lead time in weeks and whether it is the **preferred** one. The page of a supplier lists the parts it sells.

## Price

A part has **one price**, with its currency, its date and the supplier it came from. A price older than twelve months (or without a date) is shown **orange**: ask again before you quote with it. The age is set per project in `project.json › parts › price_max_age_months`.

::: note
Prices per supplier with their history and the comparison between suppliers, the bill of materials of a project, quotes, budget requests to suppliers and the list of spares of a project are part of **OpenPnID Corporate**.
:::

## Fields of your own

The page **Fields** adds a field to the catalog: a key (`warranty_years`), a label, a type (text, number, unit of measure, choice, date, yes/no), the level where it is written (any level, or parts only) and whether it is **technical** (it goes into the datasheet) or **commercial**. Fields are inherited like the attributes.

## Spares

A **spare** is an entry of kind spare: a name, a description, suppliers and a price, no class. A part (or a group) lists its spares: the spare, the **quantity per installed piece** and the kind — *commissioning*, *2 years*, *capital* — and whether it is recommended.

## Where the catalogs are

A catalog is a folder: `catalog.json` (code, name, currency, the fields, the matching keys), `suppliers.json`, one file per entry in `nodes/`, and `.trash/`. One file per entry means that a folder synchronised between computers rarely has a conflict, and a conflict touches one entry only. OpenPnID looks for catalogs in:

- the folder `parts` in the data folder of OpenPnID;
- the folders of **Settings › Program › Parts catalogs** (`project.json › toolchain › parts`): a folder that is a catalog, or a folder that holds catalogs;
- the folders of the environment variable `OPENPNID_PARTS`.

A project uses every catalog found, or only those it lists in `project.json › parts › catalogs`; new entries go to the one in `parts › write_to` (needed only when there is more than one).

## From a project into the catalog

A finished project is the quickest way to fill a catalog.

- **One object**: in the form of a tagged item (or of an object of a typical) the line *Part* has **Add to catalog**. The page shows what goes into the part — class, the attributes that describe what is bought, components, behaviour, maker and model — and proposes the groups of the catalog where it fits, best first: groups of the same class with the most attributes in common. What the chosen group already says is not written again; an attribute the group says differently is written on the part (an override) and the page says so. The tag, the name, the service and the process values (fluid, operating point, hazards, I/O channel, panel) stay in the project.
- **The whole project**: tab **Parts** › **From the project…**. The objects that are not from a catalog are grouped when they are the same thing to buy (class, attributes, components, maker, model), with how many there are and their tags; each group has a name and the group of the catalog proposed for it. Tick the ones you want and **Add the ticked ones to the catalog**. Groups marked *series* are the same but for the size: with *the ticked members of a series* they become **one new group** with what they share and **one part per size**.

The objects of a typical are counted once, for all its instances; a copy (*same as*) follows its master.

## Using parts in a project

An object of the project can come **from the catalog**. It then takes what the part says — what is bought — and keeps what belongs to the plant.

- **A new object from a part**: in the list of the items of an equipment, **+ New from the catalog…**: search, choose the part, write the name and the service, **Create**. The object is born with the class, the attributes, the components and the behaviour of the part; the database gives it its tag, as always.
- **An object you have already**: in its form, the line *Part* › **From catalog…** lists the parts of its class, best first:

  | Match | Meaning |
  |---|---|
  | **sure** | every matching key of the class is equal (valves: type, size, rating, body material, actuator, fail position, connection) — or maker and model are equal |
  | **probable** | the main keys are equal, some others are different or not said |
  | **conflict** | the part is **less** than the object asks: another size, a lower rating, another material, another connection, the opposite fail position. It can still be chosen, one by one, after reading why |

  The size and the rating of an in-line object without its own are read from its line and pipe class. **Choose** shows what will change; **Take the part** does it.

What the object takes and what it keeps:

| From the part | Kept by the object |
|---|---|
| the attributes of the part (source *vendor*, confirmed), maker and model; the value the object had before is kept and shown in the box *Part* | tag, client tag, name, service |
| the components the object does not have yet (a new object: all of them) | its components and nozzles already there, with their lines |
| behaviour | fluid, operating point, hazards, I/O channel, panel; its place in the P&ID |

An object of a typical takes the part for every instance; a copy (*same as*) follows its master.

**The copy in the project.** The project keeps the part as it was when it was taken: the section `parts` of the PFD model holds a copy of it, with its catalog, code and fingerprint. The project stays as it was quoted even when the catalog changes or cannot be reached from another computer. The box *Part* in the form of the object shows the part, its suppliers and stock code; **Unlink** makes the object a plain one again (tick *put back the values it had* to restore the attributes it had before).

**The RFQ package** of an object from the catalog says its part, stock code and suppliers with their codes, minimum order quantity and lead time.

## Match a whole project to the catalog

A customer sends a DEXPI file, or a list of items, and you build with your own components: the first job is to find out which objects your catalog already has. Tab **Parts** › **Match the project…** (and the banner that appears after a DEXPI import or an import from a spreadsheet) lists every object that is not from a catalog with the part that answers it best:

- **Accept all sure** takes every *sure* proposal at once (with a confirmation and the number);
- **Accept** / **Reject** one by one; **another…** opens the list of the candidates of that object; **Add to catalog** makes a new part from an object that has none;
- a **conflict** (the part is less than the object asks: another size, a lower rating, another material, another connection, the opposite fail position) is never in *Accept all*: it is accepted only one by one, with the reason written;
- a rejected proposal does not come back, unless the part changes in its catalog (*show rejected* shows them again).

The matching keys of each class (which attributes must be equal) are the program's, or the catalog's own: page **Fields** › *Matching keys*. An object of a typical is matched once, for every instance. Accepting is one save of the PFD model, like any other: **Unlink** takes one object back.

## The Check and the parts

| The Check says | Fix… |
|---|---|
| a part **changed in its catalog** since the project took it (the part, or a group above it) | **update**: the objects take the part as it is now (the values they had are kept and shown); **keep**: the project keeps its copy, and the warning goes away until the part changes again |
| an object is **not as its part says** (changed after it took it) | **restore**: back to the values of the part; **unlink**: the object keeps its values and is no longer from the catalog |
| a part is **not in its catalog** any more, or is **obsolete** | the project keeps using its copy; choose another part when you can |
| a catalog is **not reachable** from this computer | the project uses its copies; add the folder in Settings to compare again |

## The catalog as a spreadsheet

Tab **Parts** › *Spreadsheet (ODS)*:

- **Export ODS** writes `04_lists/parts/<CATALOG>_parts.ods` in the project folder: an index, one sheet per group at the top of the catalog (its groups, parts and spares, in the order of the tree), a sheet for the spares and parts at the top, and the sheet **Supplier rows**. A value an entry **inherits** is written in grey; the attributes are shown, read only.
- **Import ODS…** reads the changes back. The **code** is the key. What changes: description, purchase description, unit, notes, stock code, price, currency, price date, price from, the fields of the catalog (`field:…` columns) and the supplier rows. A cell left as it was is no change; an **emptied** cell takes away the value written on that entry (it is inherited again). A row **without a code** becomes a new part only when its column `create` says *yes* and its `parent` is a group of the catalog. The page shows **every change first**; **Import these changes** writes them. A file with a problem (an unknown code, a supplier not in the register, a parent that is not a group) writes nothing and says why.

Class, attributes and the tree itself are changed in the dashboard, not from the spreadsheet.

## Recipes

::: detail
**Fill a catalog from a finished project.** Tab **Parts** › **From the project…**: tick the groups you want, *the ticked members of a series* for the valves that differ only by size, **Add the ticked ones to the catalog**. Then **Match the project…** in the next project.

**A new size of a series.** The page of a part of the series › **Duplicate as…**: write the new name and the size; the rest is inherited from the group.

**The price list of a supplier.** **Export ODS**, write the new prices (price, currency, price date, price from) in the sheets, **Import ODS…**: check the changes, then **Import these changes**. Every price gets its date, so the orange ones show what still has to be asked.

**Another part for an object of a project.** In its form, *Part* › **From catalog…**, choose the other part: the object takes it, and the values it had are kept in the box *Part*. **Unlink** first only when the object should no longer be from the catalog at all.

**A series you no longer buy.** **Obsolete** its group: the parts stay in the catalog and in the projects that use them (the Check says *obsolete*), and the tree hides them unless *show obsolete* is ticked.

**One catalog for the whole office.** Put the catalog folder in a folder that is synchronised between the computers (Nextcloud, Syncthing, a network share) and add it on each computer in **Settings › Program › parts catalogs**. One file per entry: two people changing two different parts never meet; the project keeps its copies when the folder is not reachable.

**A project sent to someone without the catalog.** Nothing to do: the project carries a copy of every part it uses (the section `parts` of the PFD model). On the other computer the Check says the catalog is not reachable, and the project works as it was.
:::

## From the command line

`openpnid parts <action> key=value …` runs the operations of the catalog and prints JSON:

| Action | What it does |
|---|---|
| `catalogs` | the catalogs found and the ones this project uses |
| `tree` | the tree of a catalog, with the number of parts under every group |
| `search text=… class=… supplier=…` | parts by words and filters |
| `show code=HV-0001` | a part with what it inherits and where every field comes from |
| `new-catalog code=… name=…` | a new catalog |
| `group name=… parent=… class=…` | a new group |
| `add parent=… name=… attrs='{"size": 25}'` | a new part (`kind=spare` for a spare) |
| `edit code=… …`, `duplicate code=… changes='{…}'`, `obsolete code=…`, `delete code=…`, `restore code=…` | change, copy, retire, trash, restore |
| `supplier code=… name=…`, `supplier-row code=… supplier=… moq=…`, `spare code=… spare=SP-0001 qty=1`, `field key=… type=…` | the register, the rows, the spares, the fields |
| `start-class class=HV` | the groups of a class from the class tree |

The operations `part_from_item` (one object) and `parts_from_project` / `parts_from_project_add` (the whole project) do the same from the command line (`openpnid do …`) or for an AI; `item_add` with `part=ACME:HV-0001` makes a new object from a part, `item_link_part` and `item_unlink_part` link and unlink one; `parts_match`, `parts_match_accept` and `parts_match_reject` match a whole project; `parts_export` and `parts_import` are the spreadsheet.

`--preview` says what would happen without writing.

::: example
A series of ball valves (generic):

```
openpnid parts new-catalog code=ACME name="Acme skids"
openpnid parts supplier code=VALVCO name="Valve Co"
openpnid parts start-class class=HV
openpnid parts group parent=G-0003 name="Ball valves 3-piece SS316 PN40" attrs='{"valve_type": "ball", "rating": "PN40", "body_material": "SS316"}'
openpnid parts supplier-row code=G-0004 supplier=VALVCO moq=2 lead_time_weeks=4 preferred=true
openpnid parts add parent=G-0004 name="Ball valve DN25" attrs='{"size": 25}'
openpnid parts duplicate code=HV-0001 changes='{"name": "Ball valve DN50", "attrs": {"size": 50}}'
```
:::

## With an AI

The guide for an AI lists the operations of the catalog. A catalog is shared between projects, so what an AI writes in it is **never carried out at once**: it becomes a request that you approve (page **Requests**, or `openpnid approve <n>`). An AI does not invent prices, supplier codes, minimum quantities or stock codes: it writes them only when you give them or a document you named says them.

What to ask an AI, for example: *"match this project to the ACME catalog and tell me the conflicts"* (`parts_match`), *"which objects of this project are not from the catalog, grouped"* (`parts_from_project`), *"add these three motors to the catalog under the group of the pumps' motors"* (a request you approve), *"which parts did VALVCO quote, and how old are the prices"* (`parts_suppliers`). The messages of the catalog and what to do about them are in [Troubleshooting](help:troubleshooting#parts-catalog).
