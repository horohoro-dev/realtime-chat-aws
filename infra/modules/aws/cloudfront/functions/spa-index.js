// CloudFront Functions（cloudfront-js-2.0）の viewer request で動く。
// パスの最後の部分に「.」がない URL（/、/rooms/1 など）は画面の URL として扱い、
// S3 の /index.html を返す。React Router がブラウザの中で URL から画面を選ぶ
function handler(event) {
  var request = event.request;
  var last = request.uri.split("/").pop();
  if (last.indexOf(".") === -1) {
    request.uri = "/index.html";
  }
  return request;
}
