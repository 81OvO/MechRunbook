function samples = run_servo(installation,work,library,mode)
% Run one new Adams Controls session from a fresh x64 Windows MATLAB process.
% Modes 'closed' and 'cut' share the same model until the disturbance starts.
narginchk(4,4);
assert(ismember(string(mode),["closed","cut"]),'Expected closed or cut.');
here = fileparts(mfilename('fullpath'));
config = fullfile(here,'config.json');
bridge = fullfile(here,'..','..','..','native','controls');
installation = char(installation);
work = char(work);
library = char(library);
assert(strcmp(computer('arch'),'win64') && isfile(library) && isfolder(installation));
deck = fullfile(work,'cart_axis.adm');
template = fullfile(here,'cart_axis.adm.in');
assert(isfile(deck) && strcmp(fileread(deck),fileread(template)),'Use the unmodified cart_axis deck.');
model = 'mrMotorServo';
assert(~bdIsLoaded(model),'Use a fresh MATLAB process.');
previousDir = pwd;
previousPath = path;
oldBin = getenv('PATH');
oldSolver = getenv('MSC_CONTROLS_SOLVER_SELECT');
restore = onCleanup(@() restoreEnvironment(previousDir,previousPath,oldBin,oldSolver));
addpath(bridge);
setenv('MSC_CONTROLS_SOLVER_SELECT','CXX');
setenv('PATH',strjoin({fullfile(installation,'win64'), ...
    fullfile(installation,'controls','win64'),oldBin},pathsep));
NET.addAssembly(library);
cfg = MechRunbook.Controls.Definition.Load(config);
h = double(cfg.Interval);
assert(cfg.InputCount == 1 && cfg.OutputCount == 2);
assert(ismember(h,[0.001 0.0005]) && double(cfg.Steps)==round(0.8/h), ...
    'Use a 1 or 0.5 ms communication interval and an 800 ms run.');
load_system('simulink');
new_system(model);
discard = onCleanup(@() close_system(model,0));
set_param(model,'SolverType','Fixed-step','Solver','FixedStepDiscrete', ...
    'FixedStep',num(h),'StartTime','0','StopTime',num(h*double(cfg.Steps)), ...
    'SimulationMode','normal','SaveTime','on','TimeSaveName','tgrid','ReturnWorkspaceOutputs','on');

% Feedback and the armature state each have an explicit sample of memory.
step(model,'Target',h,0.020,0,0.010);
step(model,'Enable',h,0.350,1,double(strcmp(mode,'closed')));
step(model,'Load',h,0.350,0,-4);
step(model,'Unload',h,0.450,0,4);
combine(model,'Disturbance','++',{'Load','Unload'});
delay(model,'Sense',h);
delay(model,'Older',h);
delay(model,'PreviousCurrent',h);
wire(model,'Sense','Older',1);
combine(model,'PositionChange','+-',{'Sense','Older'});
gain(model,'Speed','PositionChange',1/h);
combine(model,'Error','+-',{'Target','Sense'});
gain(model,'Proportional','Error',1000);
gain(model,'Damping','Speed',30);
combine(model,'Request','+-',{'Proportional','Damping'});
add_block('simulink/Discontinuities/Saturation',[model '/Supply'],'LowerLimit','-8','UpperLimit','8');
wire(model,'Request','Supply',1);
add_block('simulink/Math Operations/Product',[model '/Voltage'],'Inputs','**');
wire(model,'Supply','Voltage',1);
wire(model,'Enable','Voltage',2);

% DC motor under piecewise-constant terminal voltage and speed estimate.
R = 2; L = 0.010; Kt = 0.1; Ke = 0.1; radius = 0.010;
a = exp(-R*h/L);
gain(model,'BackEMF','Speed',Ke/radius);
combine(model,'Armature','+-',{'Voltage','BackEMF'});
gain(model,'Increment','Armature',(1-a)/R);
gain(model,'Memory','PreviousCurrent',a);
combine(model,'Current','++',{'Increment','Memory'});
wire(model,'Current','PreviousCurrent',1);
gain(model,'Torque','Current',Kt);
gain(model,'Drive','Torque',1/radius);
combine(model,'TotalForce','++',{'Drive','Disturbance'});

literal = @(s) ['''' strrep(s,'''','''''') ''''];
args = strjoin({literal(config),literal(installation),literal(work)},',');
plant = [model '/Adams'];
add_block('built-in/M-S-Function',plant);
if isfield(get_param(plant,'ObjectParameters'),'MSFcnName')
    entry = 'MSFcnName';
else
    entry = 'FunctionName';
end
% Hold each prior command through the first 99% of the interval.
set_param(plant,entry,'mr_adams_aei_refined','Parameters',[args ',100']);
wire(model,'TotalForce','Adams',1);
add_block('simulink/Signal Routing/Demux',[model '/Sensors'],'Outputs','2');
wire(model,'Adams','Sensors',1);
wire(model,'Sensors','Sense',1);

names = {'Target','Sensors','Sense','Speed','Voltage','Current','Torque','Drive', ...
    'Disturbance','TotalForce','Sensors','Enable'};
add_block('simulink/Signal Routing/Mux',[model '/Log'],'Inputs',num(numel(names)));
for k = 1:numel(names)
    if k == 11
        add_line(model,'Sensors/2','Log/11');
    else
        wire(model,names{k},'Log',k);
    end
end
add_block('simulink/Sinks/To Workspace',[model '/Observe'], ...
    'VariableName','trace','SaveFormat','Array','MaxDataPoints','inf');
wire(model,'Log','Observe',1);
cd(work);
out = sim(model);
raw = [out.tgrid(:) out.trace];
ticks = (0:double(cfg.Steps))';
assert(isequal(size(raw),[numel(ticks) 13]) && all(isfinite(raw(:))));
assert(max(abs(raw(:,1)-ticks*h)) < h*1e-7,'Unexpected sample grid.');
assert(max(abs(raw(:,11)-raw(:,12))) < 1e-7,'Signed axial force mismatch.');
assert(isequal(raw(:,4),[0;raw(1:end-1,3)]),'Feedback is not delayed by one tick.');
assert(isfile(fullfile(work,'cart_axis.msg')) && isfile(fullfile(work,'cart_axis.req')));
samples = array2table(raw,'VariableNames',{'t_s','target_m','position_m','feedback_m', ...
    'speed_m_s','voltage_V','current_A','torque_Nm','drive_N','load_N','total_N','echo_N','enabled'});
end

function step(model,name,h,t,before,after)
add_block('simulink/Sources/Step',[model '/' name], ...
    'Time',num(round(t/h)*h),'Before',num(before),'After',num(after),'SampleTime',num(h));
end

function delay(model,name,h)
add_block('simulink/Discrete/Unit Delay',[model '/' name],'InitialCondition','0','SampleTime',num(h));
end

function gain(model,name,source,value)
add_block('simulink/Math Operations/Gain',[model '/' name],'Gain',num(value));
wire(model,source,name,1);
end

function combine(model,name,signs,sources)
add_block('simulink/Math Operations/Sum',[model '/' name],'Inputs',signs);
for k = 1:numel(sources)
    wire(model,sources{k},name,k);
end
end

function wire(model,source,sink,port)
add_line(model,[source '/1'],[sink '/' num(port)]);
end

function s = num(value)
s = sprintf('%.17g',value);
end

function restoreEnvironment(previousDir,previousPath,oldBin,oldSolver)
cd(previousDir);
path(previousPath);
setenv('PATH',oldBin);
setenv('MSC_CONTROLS_SOLVER_SELECT',oldSolver);
end
