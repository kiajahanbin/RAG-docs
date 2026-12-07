"""One-time offline migration snapshot generator.

Used because Django package downloads were unavailable. The generated snapshot
must pass `makemigrations --check --dry-run` once dependencies are installed.
Never rerun after deployment; subsequent changes require normal Django migrations.
"""
import ast
from pathlib import Path

root = Path(__file__).resolve().parents[1]
tree = ast.parse((root / 'app/core/models.py').read_text(encoding='utf-8'))
classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
names = {node.name for node in classes}


def serialize_field(field):
    field = ast.parse(ast.unparse(field), mode='eval').body
    if any(k.arg == 'primary_key' and isinstance(k.value, ast.Constant) and k.value.value for k in field.keywords):
        field.keywords.append(ast.keyword(arg='serialize', value=ast.Constant(False)))
    if field.func.attr in {'ForeignKey', 'ManyToManyField', 'OneToOneField'}:
        ref = field.args[0]
        if isinstance(ref, ast.Name) and ref.id in names:
            field.args[0] = ast.Constant('core.' + ref.id.lower())
        elif isinstance(ref, ast.Constant) and isinstance(ref.value, str) and ref.value in names:
            field.args[0] = ast.Constant('core.' + ref.value.lower())
    return ast.unparse(field)


lines = ['# Initial snapshot; verify with Django makemigrations --check before deployment.',
         'import uuid', 'import django.utils.timezone',
         'from django.conf import settings', 'from django.db import migrations, models',
         'from django.utils import timezone', '', 'class Migration(migrations.Migration):',
         '    initial = True', '    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]',
         '    operations = [']
deferred = []
for cls in classes:
    fields = [(node.targets[0].id, node.value) for node in cls.body
              if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
              and isinstance(node.value.func, ast.Attribute)
              and isinstance(node.value.func.value, ast.Name) and node.value.func.value.id == 'models']
    has_pk = any(any(k.arg == 'primary_key' and isinstance(k.value, ast.Constant) and k.value.value for k in field.keywords)
                 for _, field in fields)
    lines.extend(['        migrations.CreateModel(', f'            name={cls.name!r},', '            fields=['])
    if not has_pk:
        lines.append("                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),")
    for name, field in fields:
        if cls.name == 'Document' and name == 'current_version':
            deferred.append((cls.name.lower(), name, serialize_field(field)))
            continue
        lines.append(f'                ({name!r}, {serialize_field(field)}),')
    lines.append('            ],')
    for node in cls.body:
        if isinstance(node, ast.ClassDef) and node.name == 'Meta':
            for option in node.body:
                if isinstance(option, ast.Assign) and option.targets[0].id == 'constraints':
                    lines.append("            options={'constraints': " + ast.unparse(option.value) + '},')
    lines.append('        ),')
for model, name, field in deferred:
    lines.append(f'        migrations.AddField(model_name={model!r}, name={name!r}, field={field}),')
lines.append('    ]')
target = root / 'app/core/migrations/0001_initial.py'
if target.exists():
    raise SystemExit('Refusing to overwrite an existing migration.')
target.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print('Wrote initial migration snapshot; Django drift validation is still required.')
