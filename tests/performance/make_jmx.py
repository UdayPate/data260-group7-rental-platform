"""Writes xenia_load.jmx, the one JMeter plan every experiment uses (run: python tests/performance/make_jmx.py).

The plan (JMeter 5.6, core elements only, no plugins):
  - every thread logs in ONCE (POST :8001/auth/login, a guest from data/accounts.csv) and keeps token + guest_id
  - each iteration picks ONE operation at random with the weights search_pct / booking_pct / ai_pct (JMeter
    properties), then sends it:
      search   POST :8002/properties/search   (public; filters from data/searches.csv)
      booking  POST :8003/bookings/request    (Bearer token; a random listing from data/properties.csv, random future dates)
      ai       POST :8007/ai/requests         (Bearer token; a request text built from the same search row)
  - 200 / 201 / 202 and 409 (dates taken, duplicate request) count as success: they are correct answers under load.

Properties (-J on the command line), defaults in brackets: host [localhost] threads [100] ramp [20] duration [120]
search_pct [70] booking_pct [20] ai_pct [10] data_dir [tests/performance/data].
Where each request goes (defaults = each service's own port on localhost, as in every experiment so far):
protocol [http], user_port [8001] property_port [8002] booking_port [8003] ai_port [8007], and a path prefix per
service, user_prefix / property_prefix / booking_prefix / ai_prefix [empty]. To go through the app's single entry
point instead (e.g. the AWS server), load aws.properties, which sets every port to 80 and every prefix to /api/<name>:
    jmeter -n -t tests/performance/xenia_load.jmx -q tests/performance/aws.properties -Jhost=<public-ip> ...
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent

PICK = """def r = new Random()
int s = (props.getProperty('search_pct') ?: '70') as int
int b = (props.getProperty('booking_pct') ?: '20') as int
int x = r.nextInt(100)
vars.put('op', x < s ? 'search' : (x < s + b ? 'booking' : 'ai'))
def ci = java.time.LocalDate.now().plusDays(30 + r.nextInt(1000))
vars.put('check_in', ci.toString())
vars.put('check_out', ci.plusDays(1 + r.nextInt(4)).toString())
vars.put('idem', UUID.randomUUID().toString())"""


def csv(name: str) -> str:
    return f"""<CSVDataSet guiclass="TestBeanGUI" testclass="CSVDataSet" testname="{name}.csv">
  <stringProp name="filename">${{__P(data_dir,tests/performance/data)}}/{name}.csv</stringProp>
  <stringProp name="fileEncoding">UTF-8</stringProp>
  <stringProp name="variableNames"></stringProp>
  <boolProp name="ignoreFirstLine">false</boolProp>
  <stringProp name="delimiter">,</stringProp>
  <boolProp name="quotedData">false</boolProp>
  <boolProp name="recycle">true</boolProp>
  <boolProp name="stopThread">false</boolProp>
  <stringProp name="shareMode">shareMode.all</stringProp>
</CSVDataSet>
<hashTree/>"""


def header(name: str, value: str) -> str:
    return f"""<elementProp name="" elementType="Header">
  <stringProp name="Header.name">{escape(name)}</stringProp>
  <stringProp name="Header.value">{escape(value)}</stringProp>
</elementProp>"""


def sampler(label: str, service: str, port: int, path: str, body: str, auth: bool, codes: str) -> str:
    """One POST to `service` (user, property, booking or ai): its port and path prefix are JMeter properties."""
    children = ""
    if auth:
        children += f"""<HeaderManager guiclass="HeaderPanel" testclass="HeaderManager" testname="bearer">
  <collectionProp name="HeaderManager.headers">{header("Authorization", "Bearer ${token}")}</collectionProp>
</HeaderManager>
<hashTree/>"""
    children += f"""<ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" testname="status {escape(codes)}">
  <collectionProp name="Asserion.test_strings"><stringProp name="0">{escape(codes)}</stringProp></collectionProp>
  <stringProp name="Assertion.custom_message"></stringProp>
  <stringProp name="Assertion.test_field">Assertion.response_code</stringProp>
  <boolProp name="Assertion.assume_success">true</boolProp>
  <intProp name="Assertion.test_type">1</intProp>
</ResponseAssertion>
<hashTree/>"""
    return f"""<HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" testname="{label}">
  <boolProp name="HTTPSampler.postBodyRaw">true</boolProp>
  <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
    <collectionProp name="Arguments.arguments">
      <elementProp name="" elementType="HTTPArgument">
        <boolProp name="HTTPArgument.always_encode">false</boolProp>
        <stringProp name="Argument.value">{escape(body)}</stringProp>
        <stringProp name="Argument.metadata">=</stringProp>
      </elementProp>
    </collectionProp>
  </elementProp>
  <stringProp name="HTTPSampler.domain">${{__P(host,localhost)}}</stringProp>
  <stringProp name="HTTPSampler.port">${{__P({service}_port,{port})}}</stringProp>
  <stringProp name="HTTPSampler.protocol">${{__P(protocol,http)}}</stringProp>
  <stringProp name="HTTPSampler.path">${{__P({service}_prefix,)}}{path}</stringProp>
  <stringProp name="HTTPSampler.method">POST</stringProp>
  <boolProp name="HTTPSampler.follow_redirects">false</boolProp>
  <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
  <stringProp name="HTTPSampler.connect_timeout">5000</stringProp>
  <stringProp name="HTTPSampler.response_timeout">30000</stringProp>
</HTTPSamplerProxy>
<hashTree>{children}</hashTree>"""


def branch(name: str, inner: str) -> str:
    return f"""<GenericController guiclass="LogicControllerGui" testclass="GenericController" testname="{name}"/>
<hashTree>{inner}</hashTree>"""


SEARCH = '{"location":"${location}","guest_count":${guest_count},"max_price":${max_price},"amenities":["${amenity}"],"page":1,"page_size":12}'
BOOKING = ('{"property_id":"${property_id}","guest_id":"${guest_id}","check_in":"${check_in}","check_out":"${check_out}",'
           '"guest_count":1,"idempotency_key":"${idem}"}')
AI = '{"guest_id":"${guest_id}","request_text":"2 nights in ${location} for ${guest_count}, under $${max_price}, ${amenity}"}'


def plan() -> str:
    login = sampler("login", "user", 8001, "/auth/login", '{"email":"${email}","password":"demo1234"}', False, "200")
    login = login.replace("<hashTree>", """<hashTree><JSONPostProcessor guiclass="JSONPostProcessorGui" testclass="JSONPostProcessor" testname="token and guest_id">
  <stringProp name="JSONPostProcessor.referenceNames">token;guest_id</stringProp>
  <stringProp name="JSONPostProcessor.jsonPathExprs">$.token;$.user.id</stringProp>
  <stringProp name="JSONPostProcessor.match_numbers">1;1</stringProp>
  <stringProp name="JSONPostProcessor.defaultValues">NOT_FOUND;NOT_FOUND</stringProp>
</JSONPostProcessor>
<hashTree/>""", 1)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">
<hashTree>
<TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="Xenia load test (generated by make_jmx.py)">
  <boolProp name="TestPlan.functional_mode">false</boolProp>
  <boolProp name="TestPlan.serialize_threadgroups">false</boolProp>
  <elementProp name="TestPlan.user_defined_variables" elementType="Arguments" guiclass="ArgumentsPanel" testclass="Arguments">
    <collectionProp name="Arguments.arguments"/>
  </elementProp>
</TestPlan>
<hashTree>
<HeaderManager guiclass="HeaderPanel" testclass="HeaderManager" testname="JSON">
  <collectionProp name="HeaderManager.headers">{header("Content-Type", "application/json")}</collectionProp>
</HeaderManager>
<hashTree/>
{csv("accounts")}
{csv("searches")}
{csv("properties")}
<ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="users">
  <stringProp name="ThreadGroup.on_sample_error">continue</stringProp>
  <elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController">
    <boolProp name="LoopController.continue_forever">false</boolProp>
    <intProp name="LoopController.loops">-1</intProp>
  </elementProp>
  <stringProp name="ThreadGroup.num_threads">${{__P(threads,100)}}</stringProp>
  <stringProp name="ThreadGroup.ramp_time">${{__P(ramp,20)}}</stringProp>
  <boolProp name="ThreadGroup.scheduler">true</boolProp>
  <stringProp name="ThreadGroup.duration">${{__P(duration,120)}}</stringProp>
  <stringProp name="ThreadGroup.delay">0</stringProp>
  <boolProp name="ThreadGroup.same_user_on_next_iteration">true</boolProp>
</ThreadGroup>
<hashTree>
<OnceOnlyController guiclass="OnceOnlyControllerGui" testclass="OnceOnlyController" testname="log in once"/>
<hashTree>{login}</hashTree>
<TestAction guiclass="TestActionGui" testclass="TestAction" testname="pick an operation">
  <intProp name="ActionProcessor.action">1</intProp>
  <intProp name="ActionProcessor.target">0</intProp>
  <stringProp name="ActionProcessor.duration">0</stringProp>
</TestAction>
<hashTree>
<JSR223PreProcessor guiclass="TestBeanGUI" testclass="JSR223PreProcessor" testname="weights, dates, idempotency key">
  <stringProp name="scriptLanguage">groovy</stringProp>
  <stringProp name="parameters"></stringProp>
  <stringProp name="filename"></stringProp>
  <stringProp name="cacheKey">true</stringProp>
  <stringProp name="script">{escape(PICK)}</stringProp>
</JSR223PreProcessor>
<hashTree/>
</hashTree>
<SwitchController guiclass="SwitchControllerGui" testclass="SwitchController" testname="operation">
  <stringProp name="SwitchController.value">${{op}}</stringProp>
</SwitchController>
<hashTree>
{branch("search", sampler("search", "property", 8002, "/properties/search", SEARCH, False, "200"))}
{branch("booking", sampler("booking", "booking", 8003, "/bookings/request", BOOKING, True, "(200|201|202|409)"))}
{branch("ai", sampler("ai_request", "ai", 8007, "/ai/requests", AI, True, "202"))}
</hashTree>
</hashTree>
</hashTree>
</hashTree>
</jmeterTestPlan>
"""


if __name__ == "__main__":
    (HERE / "xenia_load.jmx").write_text(plan())
    print("wrote tests/performance/xenia_load.jmx")
