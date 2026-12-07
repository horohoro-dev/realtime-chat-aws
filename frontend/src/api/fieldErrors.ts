function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

// DRF は入力の誤りを {"項目名": ["メッセージ", ...]} の形で返す
export function fieldErrorMessages(body: unknown, field: string): string[] | undefined {
  if (typeof body !== "object" || body === null) {
    return undefined;
  }
  const messages: unknown = Reflect.get(body, field);
  return isStringArray(messages) && messages.length > 0 ? messages : undefined;
}

function collectMessages(value: unknown): string[] {
  if (typeof value === "string") {
    return [value];
  }
  if (Array.isArray(value)) {
    return value.flatMap(collectMessages);
  }
  if (typeof value === "object" && value !== null) {
    return Object.values(value).flatMap(collectMessages);
  }
  return [];
}

// many=True の項目の誤りは、要素ごとの誤り（{"項目名": [...]}、誤りのない要素は {}）の配列で返る。
// 要素の数などの誤りは、文字列の配列か {"non_field_errors": [...]} で返る。
// 要素ごとの誤りには itemLabel(添字) を前に付ける
export function nestedFieldErrorMessages(
  body: unknown,
  field: string,
  itemLabel: (index: number) => string | undefined = () => undefined,
): string[] | undefined {
  if (typeof body !== "object" || body === null) {
    return undefined;
  }
  const value: unknown = Reflect.get(body, field);
  const messages = Array.isArray(value)
    ? value.flatMap((item: unknown, index) => {
        if (typeof item === "string") {
          return [item];
        }
        const label = itemLabel(index);
        return collectMessages(item).map((message) =>
          label === undefined ? message : `${label}：${message}`,
        );
      })
    : collectMessages(value);
  return messages.length > 0 ? messages : undefined;
}
