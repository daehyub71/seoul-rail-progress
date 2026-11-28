import RailApp from "@/components/RailApp";
import { loadAppData } from "@/lib/data";

/**
 * 한 페이지 구성 (DESIGN §2). 데이터는 빌드 때 public/data 에서 읽어 내려준다 —
 * lines.json 이 검사를 통과하지 못하면 여기서 오류가 나 빌드가 멈춘다 (SPEC N2).
 */
export default function Page() {
  return <RailApp data={loadAppData()} />;
}
