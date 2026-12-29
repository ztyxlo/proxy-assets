import sys
from pathlib import Path
import yaml
import json
from typing import Any
from typing import TextIO
from datetime import datetime, timezone, timedelta
import ipaddress

def extract_text_rules(type_dir: Path) -> list[str]:
  text_rules = []
  exclude_fs = ["excludes.list", "global-excludes.list", "global-includes.list"]

  for rule_f in sorted(type_dir.iterdir()):
    if not rule_f.is_file() or rule_f.name in exclude_fs:
      continue

    if rule_f.suffix in [".list", ".conf", ".txt"]:
      with rule_f.open("r", encoding="utf-8") as f:
        for line in f:
          line = line.strip()

          if not line or line.startswith("#"):
            continue

          text_rules.append(line)
    elif rule_f.suffix in [".yaml", ".yml"]:
      with rule_f.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

        text_rules.extend(data.get("payload", []))

  return text_rules

def extract_text_file_rules(rule_f: Path) -> list[str]:
  if not rule_f.is_file():
    return []

  with rule_f.open("r", encoding="utf-8") as f:
    return [ line.strip() for line in f if line.strip() and not line.lstrip().startswith("#")]

def exclude_text_rules(text_rules: list[str], excludes: list[str]) -> list[str]:
  if not excludes:
    return text_rules

  exclude_set = set(excludes)

  return [rule for rule in text_rules if rule not in exclude_set]

def convert_to_mihomo_domain_rule(rule: str) -> str:
  if rule.startswith("*."):
    return f"+.{rule[2:]}"

  return rule

def convert_to_surge_domain_set_rule(rule: str) -> str:
  if rule.startswith(("+.", "*.")):
    return f".{rule[2:]}"

  return rule

def convert_to_surge_rule_set_rule(rule: str) -> str:
  try:
    network = ipaddress.ip_network(rule, strict=False)
  except ValueError:
    return rule

  if network.version == 4:
    return f"IP-CIDR,{network}"

  return f"IP-CIDR6,{network}"

def normalize_text_rules(text_rules: list[str]) -> list[str]:
  return sorted(set(text_rules))

def write_rule_metadata(client: str, rule_name: str, rule_type: str, rule_count: int, output_f: TextIO):
  if rule_type == "all-in-one":
    if client == "mihomo":
      rule_type = "all-in-one (classical)"
    elif client == "surge":
      rule_type = "all-in-one (rule-set)"

  now = datetime.now(timezone(timedelta(hours=8)))

  output_f.write(
    f"# Client: {client}\n"
    f"# Rule Name: {rule_name}\n"
    f"# Rule Type: {rule_type}\n"
    f"# Total Rules: {rule_count}\n"
    f"# Generated At: {now.strftime('%Y-%m-%d %H:%M:%S %z')}\n"
    "\n"
  )

def write_text_rules(client: str, rule_name: str, rule_type: str, rules: list[str], output_f: Path):
  with output_f.open("w", encoding="utf-8") as f:
    write_rule_metadata(client, rule_name, rule_type, len(rules), f)

    for rule in rules:
      f.write(rule + "\n")

class IndentDumper(yaml.SafeDumper):
  def increase_indent(self, flow=False, indentless=False):
    return super().increase_indent(flow=False, indentless=False)

def write_yaml_rules(client: str, rule_name: str, rule_type: str, rules: list[str], output_f: Path):
  data = {
    "payload": rules
  }

  with output_f.open("w", encoding="utf-8") as f:
    write_rule_metadata(client, rule_name, rule_type, len(rules), f)

    yaml.dump(
      data,
      f,
      Dumper=IndentDumper,
      allow_unicode=True,
      sort_keys=False,
      indent=2
    )

def convert_mihomo_domain_rule(rule: str) -> str:
  if rule.startswith("+."):
    return f"DOMAIN-SUFFIX,{rule[2:]}"

  return f"DOMAIN,{rule}"

def convert_mihomo_ipcidr_rule(rule: str) -> str:
  network = ipaddress.ip_network(rule, strict=False)

  if network.version == 4:
    return f"IP-CIDR,{network}"

  return f"IP-CIDR6,{network}"

def convert_surge_domain_set_rule(rule: str) -> str:
  if rule.startswith("."):
    return f"DOMAIN-SUFFIX,{rule[1:]}"

  return f"DOMAIN,{rule}"

def merge_mihomo_rules(domain_rules: list[str], ipcidr_rules: list[str], classical_rules: list[str]) -> list[str]:
  rules = []

  rules.extend(convert_mihomo_domain_rule(rule) for rule in domain_rules)
  rules.extend(convert_mihomo_ipcidr_rule(rule) for rule in ipcidr_rules)
  rules.extend(classical_rules)

  return normalize_text_rules(rules)

def merge_surge_rules(domain_set_rules: list[str], rule_set_rules: list[str]) -> list[str]:
  rules = []

  rules.extend(convert_surge_domain_set_rule(rule) for rule in domain_set_rules)
  rules.extend(rule_set_rules)

  return normalize_text_rules(rules)

def process_text_rules(client: str, src_dir: Path, dst_dir: Path):
  for rule_dir in sorted(src_dir.iterdir()):
    if not rule_dir.is_dir():
      continue

    rule_name = rule_dir.name
    all_rules = {}

    for type_dir in sorted(rule_dir.iterdir()):
      if not type_dir.is_dir():
        continue

      rule_type = type_dir.name

      text_rules = extract_text_rules(type_dir)

      excludes = extract_text_file_rules(type_dir / "excludes.list") + extract_text_file_rules(type_dir / "global-excludes.list")
      includes = extract_text_file_rules(type_dir / "global-includes.list")

      text_rules = exclude_text_rules(text_rules, excludes)
      text_rules.extend(includes)

      if client == "mihomo" and rule_type == "domain":
        text_rules = [convert_to_mihomo_domain_rule(rule) for rule in text_rules]

      elif client == "surge":
        if rule_type == "domain-set":
          text_rules = [convert_to_surge_domain_set_rule(rule) for rule in text_rules]
        elif rule_type == "rule-set":
          text_rules = [convert_to_surge_rule_set_rule(rule) for rule in text_rules]

      text_rules = normalize_text_rules(text_rules)

      output_dir = dst_dir / rule_name / rule_type
      output_dir.mkdir(parents=True, exist_ok=True)

      if client == "mihomo":
        write_text_rules(client, rule_name, rule_type, text_rules, output_dir / f"{rule_name}.list")
        write_yaml_rules(client, rule_name, rule_type, text_rules, output_dir / f"{rule_name}.yaml")
      elif client == "surge":
        write_text_rules(client, rule_name, rule_type, text_rules, output_dir / f"{rule_name}.list")

      all_rules[rule_type] = text_rules

    all_in_one_rules = []

    if client == "mihomo":
      all_in_one_rules = merge_mihomo_rules(all_rules.get("domain", []), all_rules.get("ipcidr", []), all_rules.get("classical", []))
    elif client == "surge":
      all_in_one_rules = merge_surge_rules(all_rules.get("domain-set", []), all_rules.get("rule-set", []))

    output_dir = dst_dir / rule_name / "all-in-one"
    output_dir.mkdir(parents=True, exist_ok=True)

    write_text_rules(client, rule_name, "all-in-one", all_in_one_rules, output_dir / f"{rule_name}.list")

def extract_json_rules(rule_dir: Path) -> list[dict[str, Any]]:
  json_rules = []
  exclude_fs = ["excludes.json", "global-excludes.json", "global-includes.json"]

  for rule_f in sorted(rule_dir.iterdir()):
    if not rule_f.is_file() or rule_f.name in exclude_fs:
      continue

    if rule_f.suffix == ".txt":
      domains = []
      domain_suffixes = []

      with rule_f.open("r", encoding="utf-8") as f:
        for line in f:
          domain = line.strip()

          if not domain or domain.startswith("#"):
            continue

          if domain.startswith("*."):
            domain_suffixes.append(domain[2:])
          elif domain.startswith("."):
            domain_suffixes.append(domain[1:])
          else:
            domains.append(domain)

      rule = {}

      if domains:
        rule["domain"] = domains

      if domain_suffixes:
        rule["domain_suffix"] = domain_suffixes

      if rule:
        json_rules.append(rule)

      continue

    if rule_f.suffix != ".json":
      continue

    with rule_f.open("r", encoding="utf-8") as f:
      data = json.load(f)

    if rule_f.name == "inline.json":
      json_rules.extend(data)
    else:
      json_rules.extend(data.get("rules", []))

  return json_rules  

def extract_json_file_rules(file: Path) -> list[dict[str, Any]]:
  if not file.is_file():
    return []

  with file.open("r", encoding="utf-8") as f:
    return json.load(f)

FIELD_CATEGORIES = {
  "domain": "domain",
  "domain_suffix": "domain",
  "domain_keyword": "domain",
  "domain_regex": "domain",
  "geosite": "domain",
  "geoip": "domain",
  "ip_cidr": "domain",
  "ip_is_private": "domain",

  "port": "port",
  "port_range": "port",

  "source_geoip": "source_ip",
  "source_ip_cidr": "source_ip",
  "source_ip_is_private": "source_ip",

  "source_port": "source_port",
  "source_port_range": "source_port"
}

NON_LIST_SCALAR_FIELDS = {
  "ip_version",
  "ip_is_private",
  "source_ip_is_private",
  "network_is_expensive",
  "network_is_constrained",
  "invert"
}

def get_rule_categories(rule: dict[str, Any]) -> tuple[str, ...]:
  return tuple(sorted({FIELD_CATEGORIES.get(key, key) for key in rule}))

def get_rule_category_fields(rule: dict[str, Any]) -> dict[str, dict[str, Any]]:
  categories = {}

  for key, value in rule.items():
    category = FIELD_CATEGORIES.get(key, key)
    categories.setdefault(category, {})[key] = value

  return categories

def exclude_json_rule(json_rule: dict[str, Any], exclude: dict[str, Any]) -> dict[str, Any]:
  new_rule = json_rule.copy()

  for key, exclude_value in exclude.items():
    if key not in new_rule:
      continue

    if key in NON_LIST_SCALAR_FIELDS:
      if new_rule[key] == exclude_value:
        del new_rule[key]
    else:
      rule_values = new_rule[key] if isinstance(new_rule[key], list) else [new_rule[key]]
      exclude_values = exclude_value if isinstance(exclude_value, list) else [exclude_value]

      new_rule[key] = [
        value for value in rule_values
        if value not in exclude_values
      ]

      if not new_rule[key]:
        del new_rule[key]

  return new_rule

def exclude_json_rules(json_rules: list[dict[str, Any]], excludes: list[dict[str, Any]]) -> list[dict[str, Any]]:
  if not excludes:
    return json_rules

  result = []

  for rule in json_rules:
    rule_categories = get_rule_categories(rule)
    new_rule = rule.copy()

    for exclude in excludes:
      exclude_categories = get_rule_categories(exclude)

      if rule_categories != exclude_categories:
        continue

      new_rule = exclude_json_rule(new_rule, exclude)

      if not new_rule:
        break

    if new_rule:
      result.append(new_rule)

  return result

def merge_json_rule(rule1: dict[str, Any], rule2: dict[str, Any]) -> dict[str, Any] | None:
  categories1 = get_rule_category_fields(rule1)
  categories2 = get_rule_category_fields(rule2)

  if categories1.keys() != categories2.keys():
    return None

  differences = [
    category
    for category in categories1
    if categories1[category] != categories2[category]
  ]

  if len(differences) != 1:
    return None

  category = differences[0]
  merged_category = {}

  for key in sorted(categories1[category].keys() | categories2[category].keys()):
    if key in NON_LIST_SCALAR_FIELDS:
      if key not in categories1[category] or key not in categories2[category]:
        return None

      value1 = categories1[category][key]
      value2 = categories2[category][key]

      if value1 != value2:
        return None

      merged_category[key] = value1
    else:
      values1 = categories1[category].get(key, [])
      values2 = categories2[category].get(key, [])

      if not isinstance(values1, list):
        values1 = [values1]

      if not isinstance(values2, list):
        values2 = [values2]

      merged_category[key] = sorted(set(values1 + values2))

  merged = {}

  for name, fields in categories1.items():
    merged.update(merged_category if name == category else fields)

  return dict(sorted(merged.items()))

def normalize_json_rules(json_rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
  normalized = []

  for rule in json_rules:
    normalized.append({
      key: value if key in NON_LIST_SCALAR_FIELDS
      else sorted(set(value if isinstance(value, list) else [value]))
      for key, value in sorted(rule.items())
    })

  normalized = list({
    json.dumps(rule, ensure_ascii=False, sort_keys=True): rule
    for rule in normalized
  }.values())

  while True:
    merged = False

    for i, rule1 in enumerate(normalized):
      for j in range(i + 1, len(normalized)):
        rule2 = normalized[j]
        new_rule = merge_json_rule(rule1, rule2)

        if new_rule is None:
          continue

        normalized[i] = new_rule
        del normalized[j]
        merged = True
        break

      if merged:
        break

    if not merged:
      break

  return sorted(
    normalized,
    key=lambda rule: json.dumps(
      rule,
      ensure_ascii=False,
      sort_keys=True
    )
  )

def write_json_rules(rules: list[dict[str, Any]], output_f: Path):
  data = {
    "version": 5,
    "rules": rules
  }

  with output_f.open("w", encoding="utf-8") as f:
    json.dump(
      data,
      f,
      ensure_ascii=False,
      indent=2
    )

def process_json_rules(src_dir: Path, dst_dir: Path):
  for rule_dir in sorted(src_dir.iterdir()):
    if not rule_dir.is_dir():
      continue

    rule_name = rule_dir.name

    json_rules = extract_json_rules(rule_dir)

    excludes = (extract_json_file_rules(rule_dir / "excludes.json") + extract_json_file_rules(rule_dir / "global-excludes.json"))
    includes = extract_json_file_rules(rule_dir / "global-includes.json")
      
    json_rules = exclude_json_rules(json_rules, excludes)
    json_rules.extend(includes)

    json_rules = normalize_json_rules(json_rules)

    output_dir = dst_dir / rule_name
    output_dir.mkdir(parents=True, exist_ok=True)

    write_json_rules(json_rules, output_dir / f"{rule_name}.json")

def process_rules(client: str, src_dir: Path, dst_dir: Path):
  if client in ["mihomo", "surge"]:
    process_text_rules(client, src_dir, dst_dir)
  elif client == "sing-box":
    process_json_rules(src_dir, dst_dir)

def main():
  client = sys.argv[1]
  src_dir = Path(sys.argv[2])
  dst_dir = Path(sys.argv[3])

  process_rules(client, src_dir, dst_dir)

if __name__ == "__main__":
  main()
