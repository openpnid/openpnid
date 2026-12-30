# Example plugin of OpenPnID — items per class

A complete plugin to copy: it counts the tagged items of the project per class, and offers one of each thing a plugin can offer —
an operation (`example_summary.class_count`), a check, a draft review rule, a chapter of the help, a page of the dashboard and an
export to CSV. It asks for the rights `read`, `extend` and `data`, and writes nothing in the project except its own folder
`plugins/example_summary/`.

```
pip install -e examples/plugin_example        # in the environment of OpenPnID
openpnid plugins enable example_summary       # shows the rights, asks for yes
openpnid do example_summary.class_count        # in a project folder
```

Restart the dashboard to see its page, its warning in the Check and its chapter in the help. The guide that walks through it is
[docs/PLUGINS.md](../../docs/PLUGINS.md). Licence: AGPL-3.0-or-later, as OpenPnID.
